from django.core.management.base import BaseCommand
from telegram import Update
from telegram.ext import ApplicationBuilder, CommandHandler, ContextTypes
import os
from auctions.models import Auction, Bid, NotificationSetting
from django.utils import timezone
from datetime import timedelta

class Command(BaseCommand):
    help = 'Run Telegram bot'

    def handle(self, *args, **options):
        TOKEN = os.getenv('TELEGRAM_BOT_TOKEN')  # Set in env
        app = ApplicationBuilder().token(TOKEN).build()

        async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
            await update.message.reply_text('Welcome! Use /active to see auctions.')

        async def active_auctions(update: Update, context: ContextTypes.DEFAULT_TYPE):
            auctions = Auction.objects.filter(is_active=True, end_time__gt=timezone.now())
            text = 'Active Auctions:\n'
            for auction in auctions:
                text += f'{auction.title}: /auction_{auction.pk}\n'
            await update.message.reply_text(text)

        async def auction_detail(update: Update, context: ContextTypes.DEFAULT_TYPE):
            pk = update.message.text.split('_')[1]
            auction = Auction.objects.get(pk=pk)
            text = f'{auction.title}\nCurrent bid: {auction.current_highest_bid} SOL\nEnds: {auction.end_time}'
            keyboard = [['Set notifications']]
            # Add keyboard
            await update.message.reply_text(text)

        app.add_handler(CommandHandler("start", start))
        app.add_handler(CommandHandler("active", active_auctions))
        app.add_handler(CommandHandler("auction", auction_detail))

        app.run_polling()