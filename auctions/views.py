from django.shortcuts import render, get_object_or_404, redirect
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
import json
from rest_framework import generics, status
from rest_framework import serializers as drf_serializers
from rest_framework.decorators import api_view, permission_classes, authentication_classes
from rest_framework.permissions import IsAuthenticated, AllowAny
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
import logging
from .models import Auction, Bid, AuctionParticipant
from .serializers import AuctionSerializer, BidSerializer
from django.utils import timezone
from decimal import Decimal
from django.db import transaction
from django.views.decorators.csrf import csrf_exempt
from django.conf import settings
# --- ADMIN PANEL ACCESS CONTROL ---
# Django admin panel should only be accessible to staff (admin) users.
# Do not allow wallet login to access admin panel.
# If you have custom admin views, decorate them with @staff_member_required.
# Example:
#   from django.contrib.admin.views.decorators import staff_member_required
#   @staff_member_required
#   def my_admin_view(request):
#       ...
# NOTE: Wallet login is for auction users only, not for admin panel access.
from django.contrib.auth import get_user_model
import json
import hashlib
import hmac
try:
    from solana.rpc.api import Client
    # Modern solana-py uses solders for types
    try:
        from solders.pubkey import Pubkey as PublicKey
        from solders.signature import Signature
    except ImportError:
        # Fallback for older versions
        from solana.publickey import PublicKey
        Signature = None
except Exception:
    Client = None
    PublicKey = None
    Signature = None

User = get_user_model()
logger = logging.getLogger(__name__)


@csrf_exempt
@api_view(['POST'])
@authentication_classes([])
@permission_classes([AllowAny])
def telegram_auth(request):
    """
    Handle Telegram Login Widget authentication.
    Verifies auth data, creates/updates User, and optionally registers in auction.
    """
    try:
        data = request.data
        telegram_user = data.get('telegram_user', {})
        auction_id = data.get('auction_id')
        
        if not telegram_user or not telegram_user.get('id'):
            return Response({'success': False, 'error': 'Invalid Telegram data'}, status=400)
        
        # Verify Telegram auth data hash
        bot_token = settings.TELEGRAM_BOT_TOKEN
        if not bot_token:
            logger.error('TELEGRAM_BOT_TOKEN not configured')
            return Response({'success': False, 'error': 'Telegram authentication not configured'}, status=500)
        
        # Verify hash according to Telegram Login Widget specification
        check_hash = telegram_user.pop('hash', None)
        if not check_hash:
            return Response({'success': False, 'error': 'Missing auth hash'}, status=400)
        
        # Create data check string
        data_check_arr = []
        for key in sorted(telegram_user.keys()):
            if telegram_user[key] is not None:
                data_check_arr.append(f"{key}={telegram_user[key]}")
        data_check_string = '\n'.join(data_check_arr)
        
        # Calculate expected hash
        secret_key = hashlib.sha256(bot_token.encode()).digest()
        hmac_hash = hmac.new(secret_key, data_check_string.encode(), hashlib.sha256).hexdigest()
        
        if hmac_hash != check_hash:
            logger.warning('Invalid Telegram auth hash for user %s', telegram_user.get('id'))
            return Response({'success': False, 'error': 'Invalid authentication hash'}, status=403)
        
        # Auth verified - create or update user
        telegram_id = str(telegram_user['id'])
        username = telegram_user.get('username', telegram_user.get('first_name', f'user_{telegram_id}'))
        first_name = telegram_user.get('first_name', '')
        last_name = telegram_user.get('last_name', '')
        
        user, created = User.objects.get_or_create(
            telegram_id=telegram_id,
            defaults={
                'username': username[:150],  # Django username max length
                'first_name': first_name[:150],
                'last_name': last_name[:150],
            }
        )
        
        if not created:
            # Update user info
            user.username = username[:150]
            user.first_name = first_name[:150]
            user.last_name = last_name[:150]
            user.save()
        
        # Store telegram_id in session
        request.session['telegram_id'] = telegram_id
        
        # Optionally register in auction if auction_id provided
        registered = False
        if auction_id:
            try:
                auction = Auction.objects.get(pk=auction_id)
                participant, p_created = AuctionParticipant.objects.get_or_create(
                    user=user,
                    auction=auction,
                    defaults={
                        'paid_fee': False,  # Requires admin approval by default
                        'max_bid': Decimal('0'),
                        'loan_amount': Decimal('0'),
                    }
                )
                
                if p_created:
                    logger.info('Created AuctionParticipant for Telegram user %s in auction %s (pending approval)', 
                               telegram_id, auction_id)
                    registered = False  # Pending approval
                else:
                    registered = participant.paid_fee
                    logger.info('Telegram user %s already registered in auction %s (paid_fee=%s)', 
                               telegram_id, auction_id, participant.paid_fee)
            except Auction.DoesNotExist:
                logger.warning('Auction %s not found for Telegram auth', auction_id)
        
        return Response({
            'success': True,
            'created': created,
            'registered': registered,
            'message': 'Logged in successfully' if created else 'Welcome back',
        })
        
    except Exception as e:
        logger.exception('Telegram auth error: %s', e)
        return Response({'success': False, 'error': str(e)}, status=500)


def home(request):
    from datetime import timedelta
    now = timezone.now()
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    week_start = now - timedelta(days=7)
    
    # Get ended auctions (sold items)
    ended_auctions = Auction.objects.filter(is_active=True, end_time__lt=now)
    
    # Today's statistics
    today_auctions = ended_auctions.filter(end_time__gte=today_start)
    today_count = today_auctions.count()
    today_prices = [a.current_highest_bid for a in today_auctions if a.bids.exists()]
    today_avg = sum(today_prices) / len(today_prices) if today_prices else 0
    
    # Last week statistics
    week_auctions = ended_auctions.filter(end_time__gte=week_start)
    week_count = week_auctions.count()
    week_prices = [a.current_highest_bid for a in week_auctions if a.bids.exists()]
    week_avg = sum(week_prices) / len(week_prices) if week_prices else 0
    
    # Total statistics
    total_count = ended_auctions.count()
    total_prices = [a.current_highest_bid for a in ended_auctions if a.bids.exists()]
    total_avg = sum(total_prices) / len(total_prices) if total_prices else 0
    total_volume = sum(total_prices) if total_prices else 0
    
    context = {
        'today_count': today_count,
        'today_avg': today_avg,
        'week_count': week_count,
        'week_avg': week_avg,
        'total_count': total_count,
        'total_avg': total_avg,
        'total_volume': total_volume,
    }
    return render(request, 'home.html', context)


@csrf_exempt
@api_view(['POST'])
def wallet_login(request):
    try:
        wallet = request.data.get('wallet')
        if not wallet:
            return Response({'error': 'No wallet provided'}, status=400)
        # Create or ensure a User record exists for this wallet, but DO NOT call Django's login().
        # Wallet users are authenticated via session keys rather than Django auth to avoid
        # interfering with admin logins on a separate subdomain.
        user, created = User.objects.get_or_create(wallet_address=wallet, defaults={'username': wallet[:10]})
        # Mark wallet in session (host-only cookie) and store on-chain balance for quick access
        request.session['wallet_address'] = wallet
        # Fetch on-chain balance for this wallet (devnet) and store in session
        try:
            ob = get_onchain_balance(wallet)
            if ob is not None:
                request.session['wallet_balance'] = float(ob)
            else:
                # Unknown balance (RPC failure)
                request.session['wallet_balance'] = None
        except Exception:
            request.session['wallet_balance'] = None
        return Response({'status': 'logged in', 'created': created})
    except Exception as e:
        return Response({'error': str(e)}, status=500)
    # unreachable fallback removed


@csrf_exempt
@api_view(['GET', 'POST'])
@authentication_classes([])
@permission_classes([AllowAny])
def wallet_logout(request):
    """Log out wallet and telegram session (does not affect Django admin auth).

    Accept both POST and GET to be resilient to redirects or link-based logout from clients.
    """
    logger = logging.getLogger(__name__)
    try:
        # Log some request meta to help diagnose intermittent 403s coming from earlier middleware
        meta_keys = ['REMOTE_ADDR', 'HTTP_REFERER', 'HTTP_USER_AGENT', 'HTTP_X_FORWARDED_FOR']
        meta = {k: request.META.get(k) for k in meta_keys}
        logger.info('Wallet logout request method=%s session=%s meta=%s', request.method, request.session.session_key, meta)
        request.session.pop('wallet_address', None)
        request.session.pop('wallet_balance', None)
        request.session.pop('telegram_id', None)
        # Ensure session is marked modified so cookie is updated
        request.session.modified = True
        logger.info('Wallet/Telegram logged out for session %s', request.session.session_key)
        return Response({'status': 'logged out'})
    except Exception as e:
        logger.exception('Failed to logout: %s', e)
        return Response({'error': 'Failed to logout'}, status=500)


@api_view(['GET'])
def wallet_status(request):
    """Return current wallet session info (address + balance) if present."""
    wallet = request.session.get('wallet_address')
    balance = request.session.get('wallet_balance')
    # If balance is missing from session, attempt to fetch it from on-chain
    if wallet and balance is None:
        try:
            ob = get_onchain_balance(wallet)
            if ob is not None:
                balance = float(ob)
                request.session['wallet_balance'] = balance
        except Exception:
            pass
    return Response({'wallet_address': wallet, 'wallet_balance': balance})


def get_wallet_user(request):
    """Return User associated with wallet or telegram session, or None.

    Priority:
      1. session['wallet_address'] -> matching User
      2. session['telegram_id'] -> matching User
      3. request.user if authenticated and has wallet_address/telegram_id and is not staff
    Admin/staff users are not treated as wallet users unless they explicitly set credentials in session.
    """
    # First check wallet session
    wallet_addr = request.session.get('wallet_address')
    if wallet_addr:
        return User.objects.filter(wallet_address=wallet_addr).first()
    
    # Then check telegram session
    telegram_id = request.session.get('telegram_id')
    if telegram_id:
        return User.objects.filter(telegram_id=telegram_id).first()
    
    # Allow non-staff Django-authenticated users who have wallet_address or telegram_id
    if request.user.is_authenticated and not getattr(request.user, 'is_staff', False):
        wa = getattr(request.user, 'wallet_address', None)
        if wa:
            return request.user
        tid = getattr(request.user, 'telegram_id', None)
        if tid:
            return request.user
    return None

def auction_list(request):
    from datetime import timedelta
    now = timezone.now()
    three_days_ago = now - timedelta(days=3)
    
    # Get all active auctions and categorize them
    all_auctions = Auction.objects.filter(is_active=True)
    
    active_auctions = []
    upcoming_auctions = []
    ended_auctions = []
    
    for auction in all_auctions:
        if auction.end_time < now:
            # Ended - only include if within last 3 days
            if auction.end_time >= three_days_ago:
                auction.status = 'Ended'
                ended_auctions.append(auction)
        elif auction.start_time > now:
            # Upcoming
            auction.status = 'Upcoming'
            upcoming_auctions.append(auction)
        else:
            # Active
            auction.status = 'Active'
            active_auctions.append(auction)
    
    # Sort each category
    # Active: ending soonest first
    active_auctions.sort(key=lambda x: x.end_time)
    # Upcoming: starting soonest first
    upcoming_auctions.sort(key=lambda x: x.start_time)
    # Ended: most recently ended first
    ended_auctions.sort(key=lambda x: x.end_time, reverse=True)
    
    # Combine: Active -> Upcoming -> Ended
    auctions = active_auctions + upcoming_auctions + ended_auctions
    
    return render(request, 'auctions/auction_list.html', {'auctions': auctions})

def auction_detail(request, pk):
    auction = get_object_or_404(Auction, pk=pk)
    bids = auction.bids.order_by('-timestamp')[:10]  # Last 10 bids
    is_registered = False
    now = timezone.now()
    if not auction.is_active:
        auction.status = 'Inactive'
    elif auction.end_time < now:
        auction.status = 'Ended'
    elif auction.start_time > now:
        auction.status = 'Upcoming'
        auction.time_left = auction.start_time - now
    else:
        auction.status = 'Active'
        auction.time_left = auction.end_time - now
    # Resolve participant either from wallet session or from authenticated non-staff user
    participant = None
    acting_user = get_wallet_user(request)
    wallet_user = acting_user  # expose to template whether a wallet-session user is present
    if acting_user:
        participant = AuctionParticipant.objects.filter(user=acting_user, auction=auction).first()
        is_registered = participant is not None and participant.paid_fee
        max_bid = participant.max_bid if participant else None
        loan_amount = participant.loan_amount if participant else 0
    else:
        is_registered = False
        max_bid = None
        loan_amount = 0
    return render(request, 'auctions/auction_detail.html', {
        'auction': auction,
        'bids': bids,
        'is_registered': is_registered,
        'max_bid': max_bid,
        'loan_amount': loan_amount,
        'wallet_user': wallet_user,
        'telegram_bot_username': getattr(settings, 'TELEGRAM_BOT_USERNAME', 'YourBotName'),
    })

def place_bid_logic(user, auction, max_bid=None, effective_total=None, wallet_balance=None, participant_loan=None):
    """
    Helper function for placing a bid and handling auto-bidding.
    Returns a dict with 'status' or 'error'.
    """
    now = timezone.now()
    if not auction.is_active or auction.end_time <= now or auction.start_time > now:
        return {'error': 'Auction not active'}

    # Do not allow staff/admin users to participate as bidders
    if getattr(user, 'is_staff', False) or getattr(user, 'is_superuser', False):
        return {'error': 'Admin/staff users are not allowed to participate in auctions'}

    participant = AuctionParticipant.objects.filter(user=user, auction=auction).first()
    if not participant or not participant.paid_fee:
        return {'error': 'Not registered'}

    # Check if user is already the highest bidder
    latest_bid = auction.bids.order_by('-timestamp').first()
    if latest_bid and latest_bid.user == user:
        return {'error': 'You are already the highest bidder'}

    current_highest = auction.current_highest_bid
    bid_amount = current_highest + auction.bid_step

    # Set max_bid if provided
    if max_bid:
        max_bid = Decimal(max_bid)
        if max_bid < bid_amount:
            return {'error': 'Max bid must be at least the next bid amount'}
        participant.max_bid = max_bid
        participant.save()
        
        # If user only sets max_bid without manually placing bid,
        # check if they can outbid current highest and auto-place initial bid
        # This triggers the race mode immediately when max_bid is set
        if latest_bid and latest_bid.user != user and max_bid >= bid_amount and eff_total_dec >= bid_amount_dec:
            logger.info('Auto-placing initial bid for user %s with max_bid %s (current: %s)', 
                       user, max_bid, current_highest)
            Bid.objects.create(user=user, auction=auction, amount=bid_amount)
            
            # Extend auction if bid in last 2 minutes
            time_to_end = auction.end_time - now
            if time_to_end.total_seconds() <= 120:
                auction.end_time = now + timezone.timedelta(minutes=2)
                auction.save()
            
            # Update current state for auto-bid loop
            current_highest_bidder = user
            # Continue to auto-bid loop to trigger race mode
        elif max_bid >= bid_amount and eff_total_dec >= bid_amount_dec and not latest_bid:
            # First bid in auction - place it automatically
            logger.info('Auto-placing first bid for user %s with max_bid %s', user, max_bid)
            Bid.objects.create(user=user, auction=auction, amount=bid_amount)
            
            time_to_end = auction.end_time - now
            if time_to_end.total_seconds() <= 120:
                auction.end_time = now + timezone.timedelta(minutes=2)
                auction.save()
            
            current_highest_bidder = user
        else:
            # User set max_bid but it's not high enough or insufficient funds
            # Just save the setting and return without placing bid
            return {'status': 'Max bid limit set', 'max_bid': float(max_bid)}

    # Validate user has sufficient effective funds to place this bid (if actually placing bid)
    # effective_total should be provided by the server as (wallet_balance + loan_amount)
    if effective_total is None:
        return {'error': 'Effective total not provided; cannot place bid'}
    try:
        eff_total_dec = Decimal(str(effective_total))
    except Exception:
        return {'error': 'Invalid effective total provided'}

    # Convert bid_amount to Decimal for comparison
    bid_amount_dec = Decimal(str(bid_amount))

    # Check if bid exceeds effective total (wallet + loan)
    # This is the ONLY limit for manual bids - max_bid is only for auto-bidding
    # Skip this check if user only set max_bid without manually placing bid
    if not max_bid and bid_amount_dec > eff_total_dec:
        # If wallet and loan breakdown available, include it for clarity
        try:
            wb = Decimal(str(wallet_balance)) if wallet_balance is not None else None
        except Exception:
            wb = None
        try:
            pl = Decimal(str(participant_loan)) if participant_loan is not None else None
        except Exception:
            pl = None
        if wb is not None or pl is not None:
            wb_disp = f"{wb:.2f}" if wb is not None else "0.00"
            pl_disp = f"{pl:.2f}" if pl is not None else "0.00"
            return {'error': f'Insufficient funds. Bid {bid_amount_dec} SOL exceeds your limit {eff_total_dec} SOL (wallet {wb_disp} + limit {pl_disp}). Increase your limit to bid higher.'}
        return {'error': f'Insufficient funds. Bid {bid_amount_dec} SOL exceeds your limit {eff_total_dec} SOL (wallet + limit). Increase your limit to bid higher.'}

    # NOTE: We do NOT check max_bid here for manual bids
    # max_bid is only used by the auto-bid system in the loop below
    # Users can always manually bid beyond their auto-bid limit using Place Bid button

    # Place the bid (only if not setting max_bid only)
    if not max_bid:
        Bid.objects.create(user=user, auction=auction, amount=bid_amount)

        # Extend auction if bid in last 2 minutes
        time_to_end = auction.end_time - now
        if time_to_end.total_seconds() <= 120:  # 2 minutes
            auction.end_time = now + timezone.timedelta(minutes=2)
            auction.save()

    # Handle auto-bidding: find participants with max_bid > bid_amount, and bid for them in a loop until no more auto-bids
    # Race mode: keep cycling through all participants who can outbid current highest
    # For each candidate, we check max_bid AND effective funds (loan_amount only, since wallet balance may have changed)
    logger = logging.getLogger(__name__)
    
    current_highest_bidder = user
    max_iterations = 100
    iteration = 0
    
    while iteration < max_iterations:
        iteration += 1
        # Calculate next bid based on current highest
        next_bid = bid_amount + auction.bid_step
        
        # Find participants who can outbid current amount (excluding current highest bidder)
        # Order by user__pk for deterministic behavior
        auto_bidders = AuctionParticipant.objects.filter(
            auction=auction,
            max_bid__gte=next_bid,
            paid_fee=True,
        ).exclude(user=current_highest_bidder).order_by('user__pk').select_related('user')

        if not auto_bidders.exists():
            # No one can outbid, race is over
            logger.debug('Auto-bid loop ended: no candidates can outbid %s SOL', next_bid)
            break

        winner_found = False
        # Iterate candidates in order
        for candidate in auto_bidders:
            wallet_addr = getattr(candidate.user, 'wallet_address', None)
            
            # Check if candidate has sufficient effective funds
            # Try to get wallet balance (may fail if RPC down); use loan as minimum
            try:
                cand_balance = get_onchain_balance(wallet_addr) if wallet_addr else Decimal('0')
                if cand_balance is None:
                    # RPC failed: use only loan_amount as effective funds
                    cand_balance = Decimal('0')
            except Exception:
                cand_balance = Decimal('0')
            
            try:
                cand_loan = Decimal(str(candidate.loan_amount)) if candidate.loan_amount else Decimal('0')
            except Exception:
                cand_loan = Decimal('0')
            
            cand_effective = cand_balance + cand_loan
            
            # Check both max_bid and effective funds
            if candidate.max_bid >= next_bid and cand_effective >= next_bid:
                # Place auto-bid
                Bid.objects.create(user=candidate.user, auction=auction, amount=next_bid)
                logger.info('Auto-bid placed: auction=%s user=%s amount=%s (balance=%s loan=%s effective=%s)', 
                           auction.pk, wallet_addr, next_bid, cand_balance, cand_loan, cand_effective)
                bid_amount = next_bid
                current_highest_bidder = candidate.user
                winner_found = True
                
                # Extend auction if auto-bid in last 2 min
                time_to_end = auction.end_time - timezone.now()
                if time_to_end.total_seconds() <= 120:
                    auction.end_time = timezone.now() + timezone.timedelta(minutes=2)
                    auction.save()
                    logger.info('Auction %s extended by 2 minutes due to auto-bid', auction.pk)
                break
            else:
                logger.debug('Auto-bid candidate %s skipped: max_bid=%s effective=%s (balance=%s loan=%s) next_bid=%s', 
                           wallet_addr, candidate.max_bid, cand_effective, cand_balance, cand_loan, next_bid)

        if not winner_found:
            # No candidate could afford to outbid, race ends
            logger.debug('Auto-bid loop ended: no candidate has sufficient funds for %s SOL', next_bid)
            break

    return {'status': 'Bid placed', 'new_highest': bid_amount}

@csrf_exempt
def place_bid(request, auction_id):
    if request.method == 'POST':
        try:
            data = json.loads(request.body)
            max_bid = data.get('max_bid')
            # Determine acting wallet user from session
            acting_user = get_wallet_user(request)
            if not acting_user:
                return JsonResponse({'error': 'Not logged in with wallet'}, status=403)
            # Use a transaction and select_for_update to ensure we read the latest loan amount
            with transaction.atomic():
                auction = Auction.objects.select_for_update().get(pk=auction_id)
                participant = AuctionParticipant.objects.select_for_update().filter(user=acting_user, auction=auction).first()
                wallet_addr = getattr(acting_user, 'wallet_address', None)
                # Prefer cached session balance (less RPCs). If not present, fetch fresh on-chain balance.
                cached = request.session.get('wallet_balance')
                obalance = None
                client_eff = None
                
                if cached is not None:
                    try:
                        wallet_balance = Decimal(str(cached))
                    except Exception:
                        wallet_balance = Decimal('0')
                else:
                    # Attempt to fetch fresh on-chain balance; get_onchain_balance returns None on RPC failure
                    obalance = get_onchain_balance(wallet_addr) if wallet_addr else None
                    if obalance is None:
                        # RPC failure: allow client to provide an `effective_total` as a
                        # best-effort fallback (client computes this from its connected wallet). This is
                        # only used when server cannot query the chain; log a warning because trusting
                        # client-supplied balances is less secure.
                        client_eff = data.get('effective_total')
                        if client_eff is not None:
                            try:
                                client_eff_dec = Decimal(str(client_eff))
                            except Exception:
                                client_eff_dec = None
                            if client_eff_dec is not None:
                                logging.getLogger(__name__).warning(
                                    'On-chain fetch failed for %s and no cached balance; using client-supplied effective_total=%s', wallet_addr, client_eff_dec
                                )
                                # Compute wallet_balance = effective_total - participant_loan (non-negative)
                                try:
                                    pl = Decimal(str(participant.loan_amount)) if (participant and participant.loan_amount) else Decimal('0')
                                except Exception:
                                    pl = Decimal('0')
                                wallet_balance = client_eff_dec - pl
                                if wallet_balance < 0:
                                    wallet_balance = Decimal('0')
                            else:
                                wallet_balance = Decimal('0')
                        else:
                            wallet_balance = Decimal('0')
                    else:
                        wallet_balance = obalance
                # Update session cache with fresh (or fallback) balance
                # Only update session if we got a real balance (not fallback 0 from RPC failure)
                if obalance is not None or client_eff is not None:
                    request.session['wallet_balance'] = float(wallet_balance)
                try:
                    participant_loan = Decimal(str(participant.loan_amount)) if (participant and participant.loan_amount) else Decimal('0')
                except Exception:
                    participant_loan = Decimal('0')
                effective_total = wallet_balance + participant_loan
                logging.getLogger(__name__).debug('place_bid: wallet=%s balance=%s loan=%s effective_total=%s', wallet_addr, wallet_balance, participant_loan, effective_total)
                # Re-run validation and place bid under the same transaction to avoid races
                result = place_bid_logic(acting_user, auction, max_bid, effective_total, wallet_balance=wallet_balance, participant_loan=participant_loan)
                if 'error' in result:
                    logging.getLogger(__name__).warning('place_bid rejected: user=%s auction=%s reason=%s wallet=%s loan=%s effective=%s', acting_user, auction.pk, result['error'], wallet_balance, participant_loan, effective_total)
                    return JsonResponse({'error': result['error']}, status=400)
                return JsonResponse(result)
        except Exception as e:
            return JsonResponse({'error': str(e)}, status=400)

@csrf_exempt
def take_loan(request, auction_id):
    """Take a loan - requires transaction signature verification."""
    if request.method == 'POST':
        from .models import PaymentTransaction
        
        try:
            data = json.loads(request.body)
            loan_amount = Decimal(str(data.get('loan_amount', 0)))
            signature = data.get('signature', '').strip()
            to_address = data.get('to_address', '').strip()
            
            if loan_amount < 1:
                return JsonResponse({'error': 'Minimum loan amount is 1 SOL'}, status=400)
            
            if not signature:
                return JsonResponse({'error': 'Transaction signature required'}, status=400)
            
            if not to_address:
                return JsonResponse({'error': 'Recipient address required'}, status=400)
            
            # Use wallet session user and lock participant row for update
            acting_user = get_wallet_user(request)
            if not acting_user:
                return JsonResponse({'error': 'Not logged in with wallet'}, status=403)
            if getattr(acting_user, 'is_staff', False) or getattr(acting_user, 'is_superuser', False):
                return JsonResponse({'error': 'Admin/staff users cannot take loans'}, status=403)

            # Check if signature already used (prevent replay attacks)
            existing_tx = PaymentTransaction.objects.filter(signature=signature).first()
            if existing_tx:
                if existing_tx.verified:
                    return JsonResponse({'error': 'Transaction signature already used'}, status=400)
                else:
                    # Pending transaction exists
                    return JsonResponse({
                        'status': 'pending',
                        'signature': signature,
                        'message': 'Transaction is being verified. Please wait...'
                    })

            with transaction.atomic():
                auction = get_object_or_404(Auction, pk=auction_id)
                participant = AuctionParticipant.objects.select_for_update().filter(user=acting_user, auction=auction).first()
                if not participant or not participant.paid_fee:
                    return JsonResponse({'error': 'Not registered'}, status=400)
                
                # Calculate expected payment (0.05 SOL per 1 SOL loan)
                loan_cost = loan_amount * Decimal('0.05')
                
                # Verify transaction on-chain
                verification = verify_solana_transaction(signature, to_address, loan_cost)
                
                if not verification.get('verified'):
                    error_msg = verification.get('error', 'Payment verification failed')
                    logger = logging.getLogger(__name__)
                    logger.warning('Loan payment verification failed: user=%s auction=%s sig=%s error=%s', 
                                 acting_user, auction.pk, signature[:16], error_msg)
                    
                    # If transaction not found or pending, create pending record
                    if 'not found' in error_msg.lower() or 'pending' in error_msg.lower():
                        wallet_addr = getattr(acting_user, 'wallet_address', 'unknown')
                        PaymentTransaction.objects.create(
                            user=acting_user,
                            auction=auction,
                            transaction_type='loan',
                            signature=signature,
                            from_address=wallet_addr,
                            to_address=to_address,
                            amount_sol=loan_cost,
                            verified=False,
                            verified_at=None
                        )
                        logger.info('Created pending loan payment record: user=%s auction=%s sig=%s amount=%s', 
                                  acting_user, auction.pk, signature[:16], loan_amount)
                        return JsonResponse({
                            'status': 'pending',
                            'signature': signature,
                            'loan_amount': float(loan_amount),
                            'message': 'Transaction submitted. Verification in progress...'
                        })
                    
                    return JsonResponse({'error': error_msg}, status=400)
                
                # Record verified transaction
                PaymentTransaction.objects.create(
                    user=acting_user,
                    auction=auction,
                    transaction_type='loan',
                    signature=signature,
                    from_address=verification['from_address'],
                    to_address=verification['to_address'],
                    amount_sol=verification['amount_sol'],
                    verified=True,
                    verified_at=timezone.now()
                )
                
                # Grant loan
                participant.loan_amount += loan_amount
                participant.save()
                
                logger = logging.getLogger(__name__)
                logger.info('Loan granted: user=%s auction=%s amount=%s cost=%s sig=%s', 
                          acting_user, auction.pk, loan_amount, loan_cost, signature[:16])
                
                return JsonResponse({
                    'status': 'Loan taken successfully',
                    'loan_amount': float(participant.loan_amount),
                    'loan_cost': float(loan_cost)
                })
        except Exception as e:
            logger = logging.getLogger(__name__)
            logger.exception('Failed to process loan: %s', e)
            return JsonResponse({'error': str(e)}, status=400)
    return JsonResponse({'error': 'Invalid method'}, status=405)

@csrf_exempt
def register_for_auction(request, auction_id):
    """Register for auction - requires transaction signature verification or simulation participant."""
    if request.method != 'POST':
        return JsonResponse({'error': 'Invalid method'}, status=405)

    from .models import PaymentTransaction, SimulationParticipant
    
    try:
        data = json.loads(request.body) if request.body else {}
        signature = data.get('signature', '').strip()
        to_address = data.get('to_address', '').strip()
    except:
        signature = ''
        to_address = ''

    auction = get_object_or_404(Auction, pk=auction_id)
    now = timezone.now()
    
    if auction.end_time <= now:
        return JsonResponse({'error': 'Auction has ended'}, status=400)
    
    acting_user = get_wallet_user(request)
    if not acting_user:
        return JsonResponse({'error': 'Not logged in with wallet'}, status=403)
    if getattr(acting_user, 'is_staff', False) or getattr(acting_user, 'is_superuser', False):
        return JsonResponse({'error': 'Admin/staff users cannot register for auctions'}, status=403)
    
    wallet_addr = getattr(acting_user, 'wallet_address', None)
    
    # Check if this is a simulation participant (free registration)
    is_simulation = SimulationParticipant.objects.filter(
        wallet_address=wallet_addr,
        auction=auction,
        active=True
    ).exists()
    
    try:
        with transaction.atomic():
            participant, created = AuctionParticipant.objects.get_or_create(
                user=acting_user,
                auction=auction
            )
            
            if not created and participant.paid_fee:
                return JsonResponse({'error': 'Already registered'}, status=400)
            
            # Get wallet balance at registration time
            wallet_balance = get_onchain_balance(wallet_addr) if wallet_addr else None
            if wallet_balance is not None:
                participant.wallet_balance_at_registration = wallet_balance
            
            participant.save()
            
            # Simulation participants register for free
            if is_simulation:
                participant.paid_fee = True
                participant.save()
                logger = logging.getLogger(__name__)
                logger.info('Simulation participant registered: user=%s auction=%s', acting_user, auction.pk)
                return JsonResponse({'status': 'Registered successfully (simulation)'})
            
            # Regular participants must pay and provide signature
            if not signature or not to_address:
                return JsonResponse({'error': 'Transaction signature and recipient address required'}, status=400)
            
            # Check if signature already used
            existing_tx = PaymentTransaction.objects.filter(signature=signature).first()
            if existing_tx:
                if existing_tx.verified:
                    return JsonResponse({'error': 'Transaction signature already used'}, status=400)
                else:
                    # Pending transaction exists - return pending status
                    return JsonResponse({
                        'status': 'pending',
                        'signature': signature,
                        'message': 'Transaction is being verified on-chain. Please wait...'
                    })
            
            # Verify transaction on-chain
            expected_fee = auction.registration_fee
            verification = verify_solana_transaction(signature, to_address, expected_fee)
            
            if not verification.get('verified'):
                error_msg = verification.get('error', 'Payment verification failed')
                logger = logging.getLogger(__name__)
                logger.warning('Registration payment verification failed: user=%s auction=%s sig=%s error=%s', 
                             acting_user, auction.pk, signature[:16], error_msg)
                
                # If transaction not found or pending, create pending record
                if 'not found' in error_msg.lower() or 'pending' in error_msg.lower():
                    wallet_addr = getattr(acting_user, 'wallet_address', 'unknown')
                    PaymentTransaction.objects.create(
                        user=acting_user,
                        auction=auction,
                        transaction_type='registration',
                        signature=signature,
                        from_address=wallet_addr,
                        to_address=to_address,
                        amount_sol=expected_fee,
                        verified=False,
                        verified_at=None
                    )
                    logger.info('Created pending payment record: user=%s auction=%s sig=%s', 
                              acting_user, auction.pk, signature[:16])
                    return JsonResponse({
                        'status': 'pending',
                        'signature': signature,
                        'message': 'Transaction submitted. Verification in progress...'
                    })
                
                return JsonResponse({'error': error_msg}, status=400)
            
            # Record verified transaction
            try:
                PaymentTransaction.objects.create(
                    user=acting_user,
                    auction=auction,
                    transaction_type='registration',
                    signature=signature,
                    from_address=verification.get('from_address', wallet_addr or ''),
                    to_address=verification.get('to_address', to_address),
                    amount_sol=verification.get('amount_sol', expected_fee),
                    verified=True,
                    verified_at=timezone.now()
                )
            except Exception as tx_err:
                logger = logging.getLogger(__name__)
                logger.exception('Failed to create payment transaction record: %s', tx_err)
                # Continue with registration even if transaction record fails
            
            # Complete registration
            participant.paid_fee = True
            participant.save()
            
            logger = logging.getLogger(__name__)
            logger.info('User registered: user=%s auction=%s fee=%s sig=%s', 
                      acting_user, auction.pk, expected_fee, signature[:16])
            
            return JsonResponse({'status': 'Registered successfully'})
    
    except Exception as e:
        logger = logging.getLogger(__name__)
        logger.exception('Registration error: %s', e)
        return JsonResponse({'error': 'Registration failed: ' + str(e)}, status=500)


@csrf_exempt
def update_max_bid(request, auction_id):
    if request.method == 'POST':
        try:
            data = json.loads(request.body)
            max_bid = data.get('max_bid')

            if max_bid is None:
                return JsonResponse({'error': 'No max_bid provided'}, status=400)

            max_bid = Decimal(str(max_bid))
            if max_bid <= 0:
                return JsonResponse({'error': 'Invalid max_bid'}, status=400)

            # Compute server-side effective total: always fetch fresh on-chain balance
            acting_user = get_wallet_user(request)
            if not acting_user:
                return JsonResponse({'error': 'Not logged in with wallet'}, status=403)
            if getattr(acting_user, 'is_staff', False) or getattr(acting_user, 'is_superuser', False):
                return JsonResponse({'error': 'Admin/staff users cannot update max bid'}, status=403)

            with transaction.atomic():
                wallet_addr = getattr(acting_user, 'wallet_address', None)
                obalance = get_onchain_balance(wallet_addr) if wallet_addr else None
                if obalance is None:
                    cached = request.session.get('wallet_balance')
                    if cached is not None:
                        logging.getLogger(__name__).warning(
                            'On-chain balance fetch failed for %s in update_max_bid, using cached session %s', wallet_addr, cached
                        )
                        try:
                            wallet_balance = Decimal(str(cached))
                        except Exception:
                            wallet_balance = Decimal('0')
                    else:
                        wallet_balance = Decimal('0')
                else:
                    wallet_balance = obalance
                # Update session cache
                request.session['wallet_balance'] = float(wallet_balance)

                auction = get_object_or_404(Auction, pk=auction_id)
                participant = AuctionParticipant.objects.select_for_update().filter(user=acting_user, auction=auction).first()
                participant_loan = participant.loan_amount if participant else Decimal('0')
                effective_total = Decimal(wallet_balance) + Decimal(participant_loan)
                logging.getLogger(__name__).debug('update_max_bid: wallet=%s balance=%s loan=%s effective_total=%s', wallet_addr, wallet_balance, participant_loan, effective_total)

            if max_bid > effective_total:
                return JsonResponse({'error': 'max_bid exceeds your available effective limit'}, status=400)

            auction = get_object_or_404(Auction, pk=auction_id)
            participant = AuctionParticipant.objects.filter(user=acting_user, auction=auction).first()
            if not participant or not participant.paid_fee:
                return JsonResponse({'error': 'Not registered'}, status=400)

            # Ensure effective_total covers at least already-granted loan amount
            try:
                participant_loan = participant.loan_amount or Decimal('0')
            except Exception:
                participant_loan = Decimal('0')

            if effective_total < participant_loan:
                return JsonResponse({'error': 'Provided effective_total is less than your recorded loan amount'}, status=400)

            participant.max_bid = max_bid
            participant.save()
            
            # Automatically trigger auto-bid: if user is not currently highest bidder, place initial bid
            # This starts the auto-bid race immediately without requiring manual "Place Bid" click
            latest_bid = auction.bids.order_by('-timestamp').first()
            user_is_highest = latest_bid and latest_bid.user == acting_user
            
            if not user_is_highest and auction.is_active:
                # Check if auction is currently active (not ended, not upcoming)
                now = timezone.now()
                if auction.start_time <= now < auction.end_time:
                    # Place initial bid to trigger auto-bid race
                    result = place_bid_logic(
                        acting_user, 
                        auction, 
                        max_bid=None,  # Don't update max_bid again
                        effective_total=effective_total,
                        wallet_balance=wallet_balance,
                        participant_loan=participant_loan
                    )
                    if 'error' in result:
                        # Max bid was set but initial bid failed - still return success for max_bid update
                        return JsonResponse({
                            'status': 'Max bid updated but initial bid failed', 
                            'max_bid': float(max_bid),
                            'bid_error': result['error']
                        })
                    else:
                        return JsonResponse({
                            'status': 'Max bid updated and bid placed', 
                            'max_bid': float(max_bid),
                            'new_highest': str(result.get('new_highest', ''))
                        })
            
            return JsonResponse({'status': 'Max bid updated', 'max_bid': float(max_bid)})
        except Exception as e:
            return JsonResponse({'error': str(e)}, status=400)
    return JsonResponse({'error': 'Invalid method'}, status=405)

# class AuctionListCreateView(generics.ListCreateAPIView):
#     queryset = Auction.objects.all()
#     serializer_class = AuctionSerializer
#     permission_classes = []

#     def list(self, request, *args, **kwargs):
#         return JsonResponse({'test': 'ok'})  # Allow viewing without auth

    def get_permissions(self):
        if self.request.method == 'POST':
            return [permission() for permission in [IsAuthenticated]]
        return []

class AuctionDetailView(generics.RetrieveUpdateDestroyAPIView):
    queryset = Auction.objects.all()
    serializer_class = AuctionSerializer
    permission_classes = [IsAuthenticated]

class BidCreateView(generics.CreateAPIView):
    serializer_class = BidSerializer
    permission_classes = [IsAuthenticated]

    def perform_create(self, serializer):
        auction = serializer.validated_data['auction']
        amount = serializer.validated_data['amount']
        if amount <= auction.current_highest_bid + auction.bid_step:
            raise drf_serializers.ValidationError("Bid too low")
        # Check if user is registered
        if not AuctionParticipant.objects.filter(user=self.request.user, auction=auction).exists():
            raise drf_serializers.ValidationError("Not registered for auction")
        serializer.save(user=self.request.user)
        # Send notifications here


def get_onchain_balance(pubkey: str) -> Decimal:
    """Return SOL balance for pubkey as Decimal."""
    logger = logging.getLogger(__name__)
    if Client is None:
        logger.warning('Solana client not available; cannot fetch balance for %s', pubkey)
        return None
    
    rpc_url = getattr(settings, 'SOLANA_RPC_URL', 'https://api.devnet.solana.com')
    client = Client(rpc_url)
    # Modern solana-py uses solders.pubkey.Pubkey; fallback to solana.publickey.PublicKey for older versions
    try:
        try:
            from solders.pubkey import Pubkey as SoldersPubkey
            pk = SoldersPubkey.from_string(pubkey)
        except ImportError:
            # Fallback to old library
            if not isinstance(pubkey, PublicKey):
                pk = PublicKey(pubkey)
            else:
                pk = pubkey
    except Exception:
        logger.exception('Invalid pubkey provided to get_onchain_balance: %s', pubkey)
        return None

    # Try a couple of times in case of transient RPC hiccups
    for attempt in range(2):
        try:
            resp = client.get_balance(pk)
            # Modern solana-py returns a Response object with .value attribute
            # Older versions return a dict
            if hasattr(resp, 'value'):
                lamports = resp.value
            elif isinstance(resp, dict):
                lamports = resp.get('result', {}).get('value')
            else:
                lamports = None
            
            if lamports is None:
                logger.warning('get_balance returned no value for %s (attempt %s)', pubkey, attempt)
                continue
            return Decimal(lamports) / Decimal(1_000_000_000)
        except TypeError:
            # The solana client may raise a TypeError if it didn't like the argument type
            logger.exception('TypeError when fetching balance for %s; pk=%r', pubkey, pk)
            return None
        except Exception:
            logger.exception('Failed to fetch on-chain balance for %s (attempt %s)', pubkey, attempt)
    return None


def get_participant_data(request, auction_id):
    """Return participant data (max_bid, loan_amount) for wallet-session user and auction."""
    try:
        acting_user = get_wallet_user(request)
        if not acting_user:
            return JsonResponse({'error': 'Not logged in with wallet'}, status=403)
        auction = get_object_or_404(Auction, pk=auction_id)
        participant = AuctionParticipant.objects.filter(user=acting_user, auction=auction).first()
        if participant:
            return JsonResponse({
                'max_bid': float(participant.max_bid) if participant.max_bid else None,
                'loan_amount': float(participant.loan_amount) if participant.loan_amount else 0
            })
        else:
            return JsonResponse({'max_bid': None, 'loan_amount': 0})
    except Exception as e:
        return JsonResponse({'error': str(e)}, status=400)


@api_view(['GET'])
@authentication_classes([])
@permission_classes([AllowAny])
def payment_status(request, signature):
    """Check the verification status of a payment transaction."""
    from .models import PaymentTransaction
    
    try:
        tx = PaymentTransaction.objects.get(signature=signature)
        
        if tx.verified:
            # Check if registration was completed
            if tx.transaction_type == 'registration':
                participant = AuctionParticipant.objects.filter(
                    user=tx.user,
                    auction=tx.auction,
                    paid_fee=True
                ).first()
                
                return JsonResponse({
                    'status': 'verified',
                    'verified_at': tx.verified_at.isoformat() if tx.verified_at else None,
                    'transaction_type': tx.transaction_type,
                    'amount_sol': float(tx.amount_sol),
                    'registered': participant is not None
                })
            else:  # loan
                participant = AuctionParticipant.objects.filter(
                    user=tx.user,
                    auction=tx.auction
                ).first()
                
                return JsonResponse({
                    'status': 'verified',
                    'verified_at': tx.verified_at.isoformat() if tx.verified_at else None,
                    'transaction_type': tx.transaction_type,
                    'amount_sol': float(tx.amount_sol),
                    'loan_amount': float(participant.loan_amount) if participant else 0
                })
        else:
            # Still pending
            return JsonResponse({
                'status': 'pending',
                'created_at': tx.created_at.isoformat(),
                'transaction_type': tx.transaction_type,
                'message': 'Transaction verification in progress'
            })
    
    except PaymentTransaction.DoesNotExist:
        return JsonResponse({
            'status': 'not_found',
            'message': 'No transaction record found'
        }, status=404)
    except Exception as e:
        logger = logging.getLogger(__name__)
        logger.exception('Failed to check payment status: %s', e)
        return JsonResponse({'error': str(e)}, status=500)


@api_view(['GET'])
@authentication_classes([])
@permission_classes([AllowAny])
def next_admin_wallet(request):
    """Get next admin wallet address in rotation for payment.
    
    Returns the next available wallet address in round-robin fashion.
    Creates rotation pointer if it doesn't exist.
    """
    from .models import AdminWallet, WalletRotationPointer
    
    try:
        with transaction.atomic():
            # Get or create rotation pointer (singleton)
            pointer, created = WalletRotationPointer.objects.select_for_update().get_or_create(
                pk=1,
                defaults={'current_index': 0}
            )
            
            # Get all active wallets ordered by id (or index if set properly)
            wallets = list(AdminWallet.objects.filter(active=True).order_by('id'))
            
            if not wallets:
                return JsonResponse({'error': 'No active admin wallets configured'}, status=500)
            
            # Use current_index as position in the list (round-robin)
            current_pos = pointer.current_index % len(wallets)
            wallet = wallets[current_pos]
            
            # Move to next position for next call (wrap around)
            pointer.current_index = (current_pos + 1) % len(wallets)
            
            # Update wallet usage stats
            wallet.last_used_at = timezone.now()
            wallet.usage_count += 1
            wallet.save()
            
            # Save pointer
            pointer.save()
            
            logger = logging.getLogger(__name__)
            logger.info('Next admin wallet: %s (index=%s, usage=%s)', wallet.address, wallet.index, wallet.usage_count)
            
            return JsonResponse({
                'address': wallet.address,
                'index': wallet.index,
                'wallet_id': wallet.id
            })
    
    except Exception as e:
        logger = logging.getLogger(__name__)
        logger.exception('Failed to get next admin wallet: %s', e)
        return JsonResponse({'error': str(e)}, status=500)


def verify_solana_transaction(signature: str, expected_recipient: str, min_amount_sol: Decimal) -> dict:
    """Verify a Solana transaction on-chain.
    
    Returns dict with 'verified': bool and 'error': str if verification fails.
    Checks that transaction exists, is confirmed, recipient matches, and amount >= min_amount_sol.
    """
    logger = logging.getLogger(__name__)
    
    if not Client:
        logger.error('Solana client not available for transaction verification')
        return {'verified': False, 'error': 'Blockchain verification unavailable'}
    
    try:
        # Use confirmed commitment for faster finality
        rpc_url = getattr(settings, 'SOLANA_RPC_URL', 'https://api.devnet.solana.com')
        client = Client(rpc_url, commitment='confirmed')
        
        # Convert string signature to Signature object if needed
        if Signature and isinstance(signature, str):
            try:
                sig_obj = Signature.from_string(signature)
            except Exception as e:
                logger.warning('Invalid signature format %s: %s', signature[:16], e)
                return {'verified': False, 'error': 'Invalid signature format'}
        else:
            sig_obj = signature
        
        # Get transaction
        try:
            tx_response = client.get_transaction(sig_obj, encoding='json', max_supported_transaction_version=0)
        except Exception as e:
            logger.warning('Failed to fetch transaction %s: %s', signature[:16] if isinstance(signature, str) else signature, e)
            return {'verified': False, 'error': 'Transaction not found or pending'}
        
        # Extract transaction data - handle both solders objects and dict
        if hasattr(tx_response, 'value'):
            tx_data = tx_response.value
        elif isinstance(tx_response, dict):
            tx_data = tx_response.get('result')
        else:
            tx_data = None
        
        if not tx_data:
            return {'verified': False, 'error': 'Transaction not found'}
        
        # Extract transaction details - solders structure is different
        # EncodedConfirmedTransactionWithStatusMeta -> transaction -> EncodedTransactionWithStatusMeta
        if hasattr(tx_data, 'transaction'):
            transaction = tx_data.transaction
        else:
            transaction = tx_data.get('transaction') if isinstance(tx_data, dict) else None
        
        if not transaction:
            return {'verified': False, 'error': 'Invalid transaction format'}
        
        # Check confirmation (meta should exist for confirmed transactions)
        # Meta is inside transaction object for solders
        if hasattr(transaction, 'meta'):
            meta = transaction.meta
        else:
            meta = transaction.get('meta') if isinstance(transaction, dict) else None
        
        # For solders, meta is wrapped in Option - check if it's None explicitly
        if meta is None:
            return {'verified': False, 'error': 'Transaction not confirmed'}
        
        # Check if transaction failed
        if hasattr(meta, 'err'):
            err = meta.err
        else:
            err = meta.get('err') if isinstance(meta, dict) else None
        
        if err:
            return {'verified': False, 'error': 'Transaction failed on-chain'}
        
        # Get the actual transaction data (solders: transaction.transaction contains UiTransaction)
        if hasattr(transaction, 'transaction'):
            tx_inner = transaction.transaction
        else:
            tx_inner = transaction.get('transaction') if isinstance(transaction, dict) else transaction
        
        if not tx_inner:
            return {'verified': False, 'error': 'Invalid transaction format'}
        
        # Get accounts and instructions from message
        if hasattr(tx_inner, 'message'):
            message = tx_inner.message
        else:
            message = tx_inner.get('message') if isinstance(tx_inner, dict) else None
        
        if not message:
            return {'verified': False, 'error': 'Invalid transaction message'}
        
        # Extract account_keys and instructions - handle solders types
        if hasattr(message, 'account_keys'):
            account_keys = [str(k) for k in message.account_keys]
        else:
            account_keys = message.get('accountKeys', []) if isinstance(message, dict) else []
        
        if hasattr(message, 'instructions'):
            instructions = message.instructions
        else:
            instructions = message.get('instructions', []) if isinstance(message, dict) else []
        
        # Find system program transfer instruction
        # System program: 11111111111111111111111111111111
        transfer_found = False
        from_address = None
        to_address = None
        amount_lamports = 0
        
        for instr in instructions:
            # Handle solders CompiledInstruction vs dict
            if hasattr(instr, 'program_id_index'):
                program_id_index = instr.program_id_index
            else:
                program_id_index = instr.get('programIdIndex') if isinstance(instr, dict) else None
            
            if program_id_index is not None and program_id_index < len(account_keys):
                program_id = account_keys[program_id_index]
                
                # Check if it's system program
                if program_id == '11111111111111111111111111111111':
                    # Parse transfer instruction
                    if hasattr(instr, 'accounts'):
                        accounts = list(instr.accounts)
                    else:
                        accounts = instr.get('accounts', []) if isinstance(instr, dict) else []
                    
                    if len(accounts) >= 2:
                        from_idx = accounts[0]
                        to_idx = accounts[1]
                        
                        if from_idx < len(account_keys) and to_idx < len(account_keys):
                            from_address = account_keys[from_idx]
                            to_address = account_keys[to_idx]
                            
                            # Get amount from data
                            if hasattr(instr, 'data'):
                                # solders returns bytes directly
                                if isinstance(instr.data, bytes):
                                    decoded_data = instr.data
                                else:
                                    # If it's string, decode from base58
                                    import base58
                                    decoded_data = base58.b58decode(str(instr.data))
                            else:
                                data = instr.get('data', '') if isinstance(instr, dict) else ''
                                if data:
                                    import base58
                                    decoded_data = base58.b58decode(data)
                                else:
                                    decoded_data = b''
                            
                            if decoded_data and len(decoded_data) >= 5:
                                try:
                                    # Skip first byte (instruction type), next 4 bytes are amount (u32 little-endian)
                                    # Actually SOL uses u64 for lamports
                                    if len(decoded_data) >= 9:
                                        amount_lamports = int.from_bytes(decoded_data[1:9], 'little')
                                    else:
                                        amount_lamports = int.from_bytes(decoded_data[1:5], 'little')
                                    transfer_found = True
                                    break
                                except Exception as e:
                                    logger.warning('Failed to decode instruction data: %s', e)
        
        if not transfer_found:
            # Fallback: check pre/post balances
            if hasattr(meta, 'pre_balances'):
                pre_balances = list(meta.pre_balances)
                post_balances = list(meta.post_balances)
            else:
                pre_balances = meta.get('preBalances', []) if isinstance(meta, dict) else []
                post_balances = meta.get('postBalances', []) if isinstance(meta, dict) else []
            
            if len(pre_balances) >= 2 and len(post_balances) >= 2 and len(account_keys) >= 2:
                # Assume first account is sender, second is recipient
                from_address = account_keys[0] if len(account_keys) > 0 else None
                to_address = account_keys[1] if len(account_keys) > 1 else None
                
                # Calculate amount transferred (difference in recipient balance)
                if len(post_balances) > 1 and len(pre_balances) > 1:
                    amount_lamports = post_balances[1] - pre_balances[1]
                    transfer_found = True
        
        if not transfer_found:
            return {'verified': False, 'error': 'No transfer instruction found'}
        
        # Verify recipient
        if to_address != expected_recipient:
            logger.warning('Transaction recipient mismatch: expected=%s actual=%s', expected_recipient, to_address)
            return {'verified': False, 'error': 'Recipient address mismatch'}
        
        # Verify amount
        amount_sol = Decimal(amount_lamports) / Decimal(1_000_000_000)
        if amount_sol < min_amount_sol:
            logger.warning('Transaction amount too low: expected>=%s actual=%s', min_amount_sol, amount_sol)
            return {'verified': False, 'error': f'Amount too low: {amount_sol} SOL (required: {min_amount_sol} SOL)'}
        
        logger.info('Transaction verified: sig=%s from=%s to=%s amount=%s SOL', 
                   signature[:16], from_address[:8] if from_address else None, to_address[:8], amount_sol)
        
        return {
            'verified': True,
            'from_address': from_address,
            'to_address': to_address,
            'amount_sol': amount_sol
        }
    
    except Exception as e:
        logger.exception('Transaction verification failed for %s: %s', signature, e)
        return {'verified': False, 'error': 'Verification error: ' + str(e)}


@csrf_exempt
@api_view(['POST'])
@authentication_classes([])
@permission_classes([AllowAny])
def link_telegram(request):
    """Link Telegram ID to wallet address."""
    try:
        data = json.loads(request.body) if request.body else {}
        telegram_id = data.get('telegram_id', '').strip()
        
        if not telegram_id:
            return JsonResponse({'error': 'No Telegram ID provided'}, status=400)
        
        acting_user = get_wallet_user(request)
        if not acting_user:
            return JsonResponse({'error': 'Not logged in with wallet'}, status=403)
        
        wallet_addr = getattr(acting_user, 'wallet_address', None)
        if not wallet_addr:
            return JsonResponse({'error': 'No wallet address found'}, status=400)
        
        # Check if Telegram ID already exists
        existing_user = User.objects.filter(telegram_id=telegram_id).first()
        if existing_user and existing_user.id != acting_user.id:
            # If different user, merge accounts or warn
            if not existing_user.wallet_address:
                # Telegram-only account, update it with wallet
                existing_user.wallet_address = wallet_addr
                existing_user.save()
                # Delete old wallet-only user
                acting_user.delete()
                request.session['wallet_address'] = wallet_addr
                return JsonResponse({'status': 'Telegram account linked with wallet'})
            else:
                return JsonResponse({'error': 'Telegram ID already linked to another wallet'}, status=400)
        
        # Update current user
        acting_user.telegram_id = telegram_id
        acting_user.save()
        
        logger = logging.getLogger(__name__)
        logger.info('Linked Telegram ID %s to wallet %s', telegram_id, wallet_addr[:8])
        
        return JsonResponse({'status': 'Telegram linked successfully'})
    
    except Exception as e:
        logger = logging.getLogger(__name__)
        logger.exception('Failed to link Telegram: %s', e)
        return JsonResponse({'error': str(e)}, status=500)
