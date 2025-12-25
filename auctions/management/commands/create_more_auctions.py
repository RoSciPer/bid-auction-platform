from django.core.management.base import BaseCommand
from auctions.models import Auction, Bid, AuctionParticipant
from django.utils import timezone
from decimal import Decimal
import random
from django.contrib.auth import get_user_model

User = get_user_model()

class Command(BaseCommand):
    help = 'Create additional auctions with specific parameters'

    def add_arguments(self, parser):
        parser.add_argument('count', type=int, help='Number of auctions to create')

    def handle(self, *args, **options):
        count = options['count']
        self.stdout.write(f'Creating {count} additional auctions...')

        now = timezone.now()
        created_count = 0

        for i in range(count):
            # Random end time - mostly in the past, some in future
            if random.random() < 0.8:  # 80% past auctions
                days_ago = random.randint(1, 365)
                hours_ago = random.randint(0, 23)
                minutes_ago = random.randint(0, 59)
                end_time = now - timezone.timedelta(days=days_ago, hours=hours_ago, minutes=minutes_ago)
                # Start time before end time
                start_days_before = random.randint(0, min(2, days_ago))
                start_time = end_time - timezone.timedelta(days=start_days_before, hours=random.randint(0, 12))
            else:  # 20% future auctions
                days_ahead = random.randint(1, 30)
                hours_ahead = random.randint(0, 23)
                minutes_ahead = random.randint(0, 59)
                end_time = now + timezone.timedelta(days=days_ahead, hours=hours_ahead, minutes=minutes_ahead)
                # Start time before end time
                start_days_before = random.randint(0, 2)
                start_time = end_time - timezone.timedelta(days=start_days_before, hours=random.randint(0, 12))

            # Fixed starting price
            starting_price = Decimal('0.01')

            # Random target highest bid between 0.22 and 0.62
            target_highest_bid = Decimal(str(round(random.uniform(0.22, 0.62), 2)))

            # Create auction first without bids
            auction = Auction.objects.create(
                title=f'Premium Auction #{2036 + i}',
                description=f'High-quality item auction #{2036 + i}. Starting at just 0.01 SOL.',
                starting_price=starting_price,
                start_time=start_time,
                end_time=end_time,
                is_active=True,
                created_at=now - timezone.timedelta(days=random.randint(0, 365))
            )

            # Create some bids for realism, ending with target highest bid
            num_bids = random.randint(3, 15)
            bid_times = []
            current_time = start_time

            for j in range(num_bids):
                # Space bids over time
                if j > 0:
                    time_increment = (end_time - current_time) / (num_bids - j + 1)
                    current_time += time_increment * random.uniform(0.1, 0.9)

                if current_time >= end_time:
                    break

                # For the last bid, use target highest bid
                if j == num_bids - 1:
                    bid_amount = target_highest_bid
                else:
                    # Intermediate bids
                    min_bid = float(starting_price) if j == 0 else float(bid_times[-1].amount) + 0.01
                    max_bid = float(target_highest_bid) - 0.01  # Leave room for final bid
                    bid_amount = Decimal(str(round(random.uniform(min_bid, max_bid), 2)))

                # Get existing user or skip
                existing_users = User.objects.all()
                if not existing_users.exists():
                    continue  # No users to bid with
                
                user = random.choice(existing_users)

                bid = Bid.objects.create(
                    auction=auction,
                    user=user,
                    amount=bid_amount,
                    timestamp=current_time
                )
                bid_times.append(bid)

            # Create some participants
            existing_users = list(User.objects.all())
            if existing_users:
                num_participants = min(random.randint(5, 20), len(existing_users))
                selected_users = random.sample(existing_users, num_participants)
                
                for user in selected_users:
                    AuctionParticipant.objects.get_or_create(
                        user=user,
                        auction=auction,
                        defaults={
                            'paid_fee': random.choice([True, False]),
                            'max_bid': Decimal(str(round(random.uniform(0.5, 2.0), 2))),
                            'loan_amount': Decimal(str(round(random.uniform(0, 0.5), 2)))
                        }
                    )

            created_count += 1
            if created_count % 100 == 0:
                self.stdout.write(f'Created {created_count} auctions...')

        self.stdout.write(self.style.SUCCESS(f'Successfully created {created_count} additional auctions'))

        # Show final statistics
        total_auctions = Auction.objects.count()
        active_auctions = Auction.objects.filter(is_active=True).count()
        total_bids = Bid.objects.count()
        total_volume = sum([a.current_highest_bid for a in Auction.objects.filter(end_time__lt=now, is_active=True) if a.bids.exists()])

        self.stdout.write(f'Total auctions: {total_auctions}')
        self.stdout.write(f'Active auctions: {active_auctions}')
        self.stdout.write(f'Total bids: {total_bids}')
        self.stdout.write(f'Total volume: {total_volume} SOL')