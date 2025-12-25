"""
Management command to run auction simulations.

Usage:
    python manage.py run_simulation --auction-id=1
    python manage.py run_simulation --all  # Run for all auctions with simulation enabled
"""
from django.core.management.base import BaseCommand
from django.utils import timezone
from auctions.models import Auction, Bid, SimulationParticipant, SimulationConfig, AuctionParticipant
from users.models import User
import random
import time


class Command(BaseCommand):
    help = 'Run auction simulation with configured participants'

    def add_arguments(self, parser):
        parser.add_argument('--auction-id', type=int, help='Auction ID to simulate')
        parser.add_argument('--all', action='store_true', help='Run simulation for all enabled auctions')
        parser.add_argument('--once', action='store_true', help='Run once and exit (default: continuous)')
        parser.add_argument('--interval', type=int, default=30, help='Check interval in seconds (default: 30)')

    def handle(self, *args, **options):
        auction_id = options.get('auction_id')
        run_all = options.get('all')
        run_once = options.get('once')
        interval = options.get('interval', 30)

        if not auction_id and not run_all:
            self.stdout.write(self.style.ERROR('Please specify --auction-id or --all'))
            return

        if run_once:
            self.run_simulation_cycle(auction_id, run_all)
        else:
            self.stdout.write(self.style.SUCCESS(f'Starting continuous simulation (interval: {interval}s)...'))
            try:
                while True:
                    self.run_simulation_cycle(auction_id, run_all)
                    time.sleep(interval)
            except KeyboardInterrupt:
                self.stdout.write(self.style.SUCCESS('\nSimulation stopped'))

    def run_simulation_cycle(self, auction_id, run_all):
        """Run one simulation cycle"""
        now = timezone.now()

        if auction_id:
            auctions = Auction.objects.filter(pk=auction_id)
        elif run_all:
            # Get all auctions with simulation enabled and currently active
            auctions = Auction.objects.filter(
                simulation_config__enabled=True,
                is_active=True,
                start_time__lte=now,
                end_time__gt=now
            )
        else:
            auctions = []

        for auction in auctions:
            try:
                self.simulate_auction(auction)
            except Exception as e:
                self.stdout.write(self.style.ERROR(f'Error simulating auction {auction.pk}: {e}'))

    def simulate_auction(self, auction):
        """Simulate bids for a single auction"""
        now = timezone.now()

        # Check if auction is active
        if not auction.is_active or auction.start_time > now or auction.end_time <= now:
            return

        # Get simulation config
        try:
            config = auction.simulation_config
        except SimulationConfig.DoesNotExist:
            self.stdout.write(self.style.WARNING(f'No simulation config for auction {auction.pk}'))
            return

        if not config.enabled:
            return

        # Check if it's time to simulate
        if config.last_simulation_at:
            time_since_last = (now - config.last_simulation_at).total_seconds()
            min_interval = config.min_interval_seconds
            if time_since_last < min_interval:
                # Not time yet
                return

        # Decide if we should bid based on probability
        if random.random() > config.bid_probability:
            config.last_simulation_at = now
            config.save()
            return

        # Get all active simulation participants (regardless of auction assignment)
        participants = SimulationParticipant.objects.filter(active=True)

        if not participants.exists():
            self.stdout.write(self.style.WARNING(f'No active simulation participants found'))
            return

        # Select random participant
        participant = random.choice(list(participants))

        # Get or create User for this wallet
        user, created = User.objects.get_or_create(
            wallet_address=participant.wallet_address,
            defaults={'username': participant.wallet_address[:10]}
        )

        # Get or create AuctionParticipant (simulation participants don't need to pay)
        auction_participant, _ = AuctionParticipant.objects.get_or_create(
            user=user,
            auction=auction,
            defaults={'paid_fee': True}  # Simulation participants auto-registered
        )
        if not auction_participant.paid_fee:
            auction_participant.paid_fee = True
            auction_participant.save()

        # Check if this user is already highest bidder
        latest_bid = auction.bids.order_by('-timestamp').first()
        if latest_bid and latest_bid.user == user:
            # Already highest, don't bid again
            config.last_simulation_at = now
            config.save()
            return

        # Calculate bid amount
        current_highest = auction.current_highest_bid
        bid_amount = current_highest + auction.bid_step

        # Place simulated bid
        Bid.objects.create(
            user=user,
            auction=auction,
            amount=bid_amount
        )

        self.stdout.write(
            self.style.SUCCESS(
                f'Simulated bid: {participant.wallet_address[:8]}... → {bid_amount} SOL on auction {auction.pk}'
            )
        )

        # Extend auction if bid in last 2 minutes
        time_to_end = auction.end_time - now
        if time_to_end.total_seconds() <= 120:
            auction.end_time = now + timezone.timedelta(minutes=2)
            auction.save()
            self.stdout.write(self.style.SUCCESS(f'Auction {auction.pk} extended by 2 minutes'))

        # Update config
        config.last_simulation_at = now
        config.save()

        # Random delay for next simulation
        next_delay = random.randint(config.min_interval_seconds, config.max_interval_seconds)
        self.stdout.write(f'Next simulation in ~{next_delay} seconds')
