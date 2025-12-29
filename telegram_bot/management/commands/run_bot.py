from django.core.management.base import BaseCommand
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ApplicationBuilder, CommandHandler, ContextTypes, CallbackQueryHandler
import os
from auctions.models import Auction, Bid, NotificationSetting
from django.utils import timezone
from datetime import timedelta
from users.models import User

class Command(BaseCommand):
    help = 'Run Telegram bot'

    def handle(self, *args, **options):
        TOKEN = os.getenv('TELEGRAM_BOT_TOKEN')  # Set in env
        if not TOKEN:
            self.stdout.write(self.style.ERROR('TELEGRAM_BOT_TOKEN not set in environment'))
            return
            
        app = ApplicationBuilder().token(TOKEN).build()

        async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
            telegram_id = str(update.effective_user.id)
            telegram_username = update.effective_user.username or ''
            
            # Save or update user's Telegram ID
            user, created = User.objects.get_or_create(
                telegram_id=telegram_id,
                defaults={
                    'username': f'tg_{telegram_id}',
                    'telegram_id': telegram_id
                }
            )
            
            if created:
                await update.message.reply_text(
                    f'✅ Welcome! Your Telegram ID has been saved.\n\n'
                    f'Use /active to see active auctions.\n'
                    f'To link with your wallet, connect on: https://bid.bidsolana.xyz'
                )
            else:
                wallet_info = f'\n💰 Wallet: {user.wallet_address}' if user.wallet_address else '\n⚠️ No wallet linked yet'
                await update.message.reply_text(
                    f'👋 Welcome back!{wallet_info}\n\n'
                    f'Use /active to see active auctions.'
                )

        async def active_auctions(update: Update, context: ContextTypes.DEFAULT_TYPE):
            auctions = Auction.objects.filter(is_active=True, end_time__gt=timezone.now())
            text = '🎯 Active Auctions:\n\n'
            for auction in auctions:
                text += f'• {auction.title}\n'
                text += f'  Current: {auction.current_highest_bid} SOL\n'
                text += f'  Ends: {auction.end_time.strftime("%Y-%m-%d %H:%M UTC")}\n\n'
            
            if not auctions:
                text = '❌ No active auctions at the moment.'
                
            await update.message.reply_text(text)

        async def my_stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
            telegram_id = str(update.effective_user.id)
            
            try:
                user = User.objects.get(telegram_id=telegram_id)
                wallet = user.wallet_address or 'Not linked'
                
                # Get participation stats
                from auctions.models import AuctionParticipant
                participations = AuctionParticipant.objects.filter(user=user).count()
                bids = Bid.objects.filter(user=user).count()
                
                text = f'📊 Your Stats:\n\n'
                text += f'💰 Wallet: {wallet}\n'
                text += f'🎫 Registrations: {participations}\n'
                text += f'🔨 Bids placed: {bids}\n'
                
                await update.message.reply_text(text)
            except User.DoesNotExist:
                await update.message.reply_text('⚠️ Please use /start first to register.')

        app.add_handler(CommandHandler("start", start))
        app.add_handler(CommandHandler("active", active_auctions))
        app.add_handler(CommandHandler("stats", my_stats))

        self.stdout.write(self.style.SUCCESS('Bot started successfully'))
        app.run_polling()