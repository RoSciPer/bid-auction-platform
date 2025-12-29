from django.core.management.base import BaseCommand
from django.conf import settings
from auctions.views import get_onchain_balance
from auctions.models import AuctionParticipant
from decimal import Decimal
import logging

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = 'Check account balances for participants in batches using getMultipleAccounts suggestion'

    def add_arguments(self, parser):
        parser.add_argument('--batch-size', type=int, default=100, help='Accounts per batch')
        parser.add_argument('--auction', type=int, help='Limit to a single auction id')

    def handle(self, *args, **options):
        batch = options.get('batch_size', 100)
        auction_id = options.get('auction')

        qs = AuctionParticipant.objects.all().select_related('user')
        if auction_id:
            qs = qs.filter(auction_id=auction_id)

        total = qs.count()
        self.stdout.write(f'Checking {total} participants in batches of {batch}...')

        offset = 0
        while offset < total:
            batch_qs = qs[offset:offset+batch]
            for p in batch_qs:
                wallet = getattr(p.user, 'wallet_address', None)
                if not wallet:
                    continue
                try:
                    bal = get_onchain_balance(wallet)
                    if bal is not None:
                        # update cached registration balance if unset
                        if not p.wallet_balance_at_registration:
                            p.wallet_balance_at_registration = bal
                            p.save(update_fields=['wallet_balance_at_registration'])
                        self.stdout.write(f'{wallet}: {bal} SOL')
                    else:
                        self.stdout.write(f'{wallet}: RPC failure')
                except Exception as e:
                    logger.exception('Error fetching balance for %s: %s', wallet, e)
            offset += batch
