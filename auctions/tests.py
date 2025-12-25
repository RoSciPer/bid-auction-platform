from django.test import TestCase, Client
from django.urls import reverse
from decimal import Decimal
from .models import Auction, AuctionParticipant, Bid
from django.contrib.auth import get_user_model
from unittest.mock import patch
from django.utils import timezone

User = get_user_model()


from django.test import override_settings

@override_settings(SECURE_SSL_REDIRECT=False)
class LoanAndBidTests(TestCase):
	def setUp(self):
		self.client = Client()
		# Create users
		self.user = User.objects.create(username='wallet1', wallet_address='WALLET1')
		self.auction = Auction.objects.create(title='Test', starting_price=5.0, bid_step=Decimal('0.01'), start_time=timezone.now() - timezone.timedelta(minutes=10), end_time=timezone.now() + timezone.timedelta(hours=1), is_active=True)
		self.participant = AuctionParticipant.objects.create(user=self.user, auction=self.auction, paid_fee=True, loan_amount=Decimal('0'), max_bid=None)

	@patch('auctions.views.get_onchain_balance')
	def test_place_bid_after_loan_increase(self, mock_balance):
		# wallet balance 4.46
		mock_balance.return_value = Decimal('4.46')
		# login
		resp = self.client.post(reverse('auctions:wallet_login'), data={'wallet': 'WALLET1'}, content_type='application/json')
		self.assertEqual(resp.status_code, 200)
		# Take loan
		resp = self.client.post(reverse('auctions:take_loan', args=[self.auction.id]), data={'loan_amount': 1}, content_type='application/json')
		self.assertEqual(resp.status_code, 200)
		# Now place bid (next bid should be starting_price + bid_step)
		resp = self.client.post(reverse('auctions:place_bid', args=[self.auction.id]), data={}, content_type='application/json')
		# If it failed, include server response to help debugging
		if resp.status_code != 200:
			try:
				body = resp.json()
			except Exception:
				body = resp.content
			self.fail(f'place_bid failed: {resp.status_code} {body}')
		self.assertIn('status', resp.json())

	@patch('auctions.views.get_onchain_balance')
	def test_bid_shows_you_for_wallet_session(self, mock_balance):
		mock_balance.return_value = Decimal('10')
		# login via wallet session
		resp = self.client.post(reverse('auctions:wallet_login'), data={'wallet': 'WALLET1'}, content_type='application/json')
		self.assertEqual(resp.status_code, 200)
		# Ensure participant is registered and can bid
		self.participant.paid_fee = True
		self.participant.save()
		# Place bid
		resp = self.client.post(reverse('auctions:place_bid', args=[self.auction.id]), data={}, content_type='application/json')
		self.assertEqual(resp.status_code, 200)
		# Fetch auction detail and ensure '(YOU)' is next to our bid
		resp = self.client.get(reverse('auctions:auction_detail', args=[self.auction.id]))
		self.assertEqual(resp.status_code, 200)
		content = resp.content.decode('utf-8')
		self.assertIn('(YOU)', content)

	@patch('auctions.views.get_onchain_balance')
	def test_autobid_respects_funds(self, mock_balance):
		# Setup: two participants, A (current bidder) and B (auto bidder)
		mock_balance.side_effect = [Decimal('5.1'), Decimal('0.0')]  # A has 5.1, B has 0
		# Create second user B and participant
		user_b = User.objects.create(username='walletB', wallet_address='WALLETB')
		part_b = AuctionParticipant.objects.create(user=user_b, auction=self.auction, paid_fee=True, max_bid=Decimal('10'), loan_amount=Decimal('0'))
		# Login as A and place a bid
		resp = self.client.post(reverse('auctions:wallet_login'), data={'wallet': 'WALLET1'}, content_type='application/json')
		self.assertEqual(resp.status_code, 200)
		resp = self.client.post(reverse('auctions:place_bid', args=[self.auction.id]), data={}, content_type='application/json')
		self.assertEqual(resp.status_code, 200)
		# Since B has 0 onchain balance and no loan, autobid should skip B; verify latest highest is by A
		self.assertEqual(self.auction.bids.order_by('-amount').first().user.wallet_address, 'WALLET1')

	@patch('auctions.views.get_onchain_balance')
	def test_insufficient_funds(self, mock_balance):
		mock_balance.return_value = Decimal('0')
		# login
		resp = self.client.post(reverse('auctions:wallet_login'), data={'wallet': 'WALLET1'}, content_type='application/json')
		self.assertEqual(resp.status_code, 200)
		# ensure loan is 0
		self.participant.loan_amount = Decimal('0')
		self.participant.save()
		# place bid should fail
		resp = self.client.post(reverse('auctions:place_bid', args=[self.auction.id]), data={}, content_type='application/json')
		self.assertEqual(resp.status_code, 400)
		self.assertIn('error', resp.json())
		# Error message should include wallet and loan breakdown when available
		self.assertIn('wallet', resp.json().get('error', ''))

	@patch('auctions.views.get_onchain_balance')
	def test_wallet_balance_shown_in_session(self, mock_balance):
		mock_balance.return_value = Decimal('2.5')
		resp = self.client.post(reverse('auctions:wallet_login'), data={'wallet': 'WALLET1'}, content_type='application/json')
		self.assertEqual(resp.status_code, 200)
		session = self.client.session
		self.assertIn('wallet_balance', session)

	@patch('auctions.views.get_onchain_balance')
	def test_wallet_session_shows_participation_ui(self, mock_balance):
		# Simulate a wallet with some balance and log in via wallet endpoint
		mock_balance.return_value = Decimal('3.0')
		resp = self.client.post(reverse('auctions:wallet_login'), data={'wallet': 'WALLET1'}, content_type='application/json')
		self.assertEqual(resp.status_code, 200)
		# Fetch auction detail page and assert it shows registration UI (no login alert)
		resp = self.client.get(reverse('auctions:auction_detail', args=[self.auction.id]))
		self.assertEqual(resp.status_code, 200)
		content = resp.content.decode('utf-8')
		self.assertNotIn('Please login with your Solana wallet to participate.', content)
		self.assertIn('Register for Auction', content)

	@patch('auctions.views.get_onchain_balance')
	def test_place_bid_with_rpc_failure_uses_cached_balance(self, mock_balance):
		# Simulate RPC failure returning None
		mock_balance.return_value = None
		# login (sets wallet_address in session)
		resp = self.client.post(reverse('auctions:wallet_login'), data={'wallet': 'WALLET1'}, content_type='application/json')
		self.assertEqual(resp.status_code, 200)
		# Ensure participant has a loan of 1 SOL
		self.participant.loan_amount = Decimal('1')
		self.participant.save()
		# Set cached session wallet_balance to 4.5 (so effective_total = 5.5)
		session = self.client.session
		session['wallet_balance'] = 4.5
		session.save()
		# Place bid: next bid is starting_price + bid_step = 5.01 -> should succeed
		resp = self.client.post(reverse('auctions:place_bid', args=[self.auction.id]), data={}, content_type='application/json')
		self.assertEqual(resp.status_code, 200)
		self.assertIn('status', resp.json())

	@patch('auctions.views.get_onchain_balance')
	def test_place_bid_with_rpc_failure_uses_client_effective_total(self, mock_balance):
		# RPC fails
		mock_balance.return_value = None
		resp = self.client.post(reverse('auctions:wallet_login'), data={'wallet': 'WALLET1'}, content_type='application/json')
		self.assertEqual(resp.status_code, 200)
		# No cached session balance (simulate zero)
		session = self.client.session
		session.pop('wallet_balance', None)
		session.save()
		# Participant takes 1 SOL loan
		self.participant.loan_amount = Decimal('1')
		self.participant.save()
		# Client claims effective_total 5.5 (wallet 4.5 + loan 1) -> next bid 5.01 should succeed
		resp = self.client.post(reverse('auctions:place_bid', args=[self.auction.id]), data={'effective_total': 5.5}, content_type='application/json')
		self.assertEqual(resp.status_code, 200)
		self.assertIn('status', resp.json())

	def test_wallet_logout_clears_session(self):
		# login first
		resp = self.client.post(reverse('auctions:wallet_login'), data={'wallet': 'WALLET1'}, content_type='application/json')
		self.assertEqual(resp.status_code, 200)
		session = self.client.session
		self.assertIn('wallet_address', session)
		# logout (POST)
		resp = self.client.post(reverse('auctions:wallet_logout'), content_type='application/json')
		self.assertEqual(resp.status_code, 200)
		session = self.client.session
		self.assertNotIn('wallet_address', session)
		self.assertNotIn('wallet_balance', session)
		# login again
		resp = self.client.post(reverse('auctions:wallet_login'), data={'wallet': 'WALLET1'}, content_type='application/json')
		self.assertEqual(resp.status_code, 200)
		# logout via GET should also work
		resp = self.client.get(reverse('auctions:wallet_logout'))
		self.assertEqual(resp.status_code, 200)
		session = self.client.session
		self.assertNotIn('wallet_address', session)
		self.assertNotIn('wallet_balance', session)

	def test_wallet_logout_clears_session(self):
		# login first
		resp = self.client.post(reverse('auctions:wallet_login'), data={'wallet': 'WALLET1'}, content_type='application/json')
		self.assertEqual(resp.status_code, 200)
		session = self.client.session
		self.assertIn('wallet_address', session)
		# logout
		resp = self.client.post(reverse('auctions:wallet_logout'), content_type='application/json')
		self.assertEqual(resp.status_code, 200)
		session = self.client.session
		self.assertNotIn('wallet_address', session)
