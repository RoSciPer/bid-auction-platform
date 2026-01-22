from django.contrib import admin
import subprocess
import os
import signal
import sys
import time
from django.shortcuts import render, redirect
from django.urls import path
from django.http import HttpResponse
from django import forms
from django.contrib.admin import widgets
import csv
import io
from datetime import datetime, timedelta
from decimal import Decimal
from django.core.files.base import ContentFile
from django.db import models
from .models import (
    Auction, Bid, AuctionParticipant, NotificationSetting,
    AdminWallet, WalletRotationPointer, SimulationParticipant, 
    SimulationConfig, PaymentTransaction
)

class CSVImportForm(forms.Form):
    csv_file = forms.FileField(label='CSV File', help_text='Upload CSV with wallet addresses (one per line)')

class BulkAuctionForm(forms.Form):
    count = forms.IntegerField(min_value=1, max_value=1000, label='Number of Auctions', help_text='How many auctions to create')
    start_datetime = forms.SplitDateTimeField(
        label='First Auction Start Time',
        help_text='When the first auction starts',
        widget=widgets.AdminSplitDateTime()
    )
    end_datetime = forms.SplitDateTimeField(
        label='First Auction End Time',
        help_text='When the first auction ends',
        widget=widgets.AdminSplitDateTime()
    )
    interval_seconds = forms.IntegerField(min_value=1, label='Interval Between Auctions (seconds)', help_text='Time gap between consecutive auctions')
    title_prefix = forms.CharField(max_length=100, initial='Bulk Auction', label='Title Prefix', help_text='Prefix for auction titles')
    description = forms.CharField(widget=forms.Textarea, initial='Bulk created auction', label='Description', help_text='Description for all auctions')
    image = forms.ImageField(required=False, label='Image', help_text='Image for all auctions (optional)')
    starting_price = forms.DecimalField(min_value=Decimal('0.01'), max_digits=10, decimal_places=2, initial=Decimal('0.01'), label='Starting Price (SOL)')
    bid_step = forms.DecimalField(min_value=Decimal('0.01'), max_digits=10, decimal_places=2, initial=Decimal('0.01'), label='Bid Step (SOL)')
    registration_fee = forms.DecimalField(min_value=Decimal('0'), max_digits=10, decimal_places=2, initial=Decimal('0.01'), label='Registration Fee (SOL)')
    items_count = forms.IntegerField(min_value=1, initial=1, label='Items Count', help_text='Number of items in each auction')
    is_active = forms.BooleanField(initial=True, required=False, label='Active')

# Add inlines for better grouping - pirms AuctionAdmin deklarācijas
class BidInline(admin.TabularInline):
    model = Bid
    extra = 0
    readonly_fields = ('user', 'amount', 'timestamp')
    can_delete = False
    
    def has_add_permission(self, request, obj=None):
        return False

class ParticipantInline(admin.TabularInline):
    model = AuctionParticipant
    extra = 0
    readonly_fields = ('user', 'registered_at', 'paid_fee', 'max_bid', 'loan_amount')
    can_delete = False
    
    def has_add_permission(self, request, obj=None):
        return False

@admin.register(Auction)
class AuctionAdmin(admin.ModelAdmin):
    list_display = ('title', 'starting_price', 'bid_step', 'items_count', 'start_time', 'end_time', 'is_active', 'participant_count', 'bid_count')
    list_filter = ('is_active', 'start_time', 'end_time')
    search_fields = ('title', 'description')
    fields = ('title', 'description', 'image', 'starting_price', 'bid_step', 'registration_fee', 'items_count', 'start_time', 'end_time', 'is_active')
    inlines = [ParticipantInline, BidInline]
    
    def participant_count(self, obj):
        return obj.auctionparticipant_set.count()
    participant_count.short_description = 'Participants'
    
    def bid_count(self, obj):
        return obj.bids.count()
    bid_count.short_description = 'Bids'
    
    def get_urls(self):
        urls = super().get_urls()
        custom_urls = [
            path('bulk-create/', self.admin_site.admin_view(self.bulk_create_auctions_view), name='auction_bulk_create'),
        ]
        return custom_urls + urls
    
    def bulk_create_auctions_view(self, request):
        if request.method == 'POST':
            form = BulkAuctionForm(request.POST, request.FILES)
            if form.is_valid():
                count = form.cleaned_data['count']
                start_datetime = form.cleaned_data['start_datetime']
                end_datetime = form.cleaned_data['end_datetime']
                interval_seconds = form.cleaned_data['interval_seconds']
                title_prefix = form.cleaned_data['title_prefix']
                description = form.cleaned_data['description']
                uploaded_image = form.cleaned_data.get('image')
                starting_price = form.cleaned_data['starting_price']
                bid_step = form.cleaned_data['bid_step']
                registration_fee = form.cleaned_data['registration_fee']
                items_count = form.cleaned_data['items_count']
                is_active = form.cleaned_data['is_active']
                
                auctions_created = 0
                current_start = start_datetime
                current_end = end_datetime
                
                for i in range(count):
                    auction = Auction.objects.create(
                        title=f'{title_prefix} #{i+1}',
                        description=description,
                        starting_price=starting_price,
                        bid_step=bid_step,
                        registration_fee=registration_fee,
                        items_count=items_count,
                        start_time=current_start,
                        end_time=current_end,
                        is_active=is_active
                    )
                    
                    # Pievienojam attēlu, ja ir augšupielādēts
                    if uploaded_image:
                        auction.image.save(
                            uploaded_image.name,
                            ContentFile(uploaded_image.read()),
                            save=True
                        )
                        uploaded_image.seek(0)  # Reset for next iteration
                    
                    # Move to next time slot
                    current_start += timedelta(seconds=interval_seconds)
                    current_end += timedelta(seconds=interval_seconds)
                    auctions_created += 1
                
                self.message_user(request, f'Successfully created {auctions_created} auctions.')
                return redirect('..')
        else:
            form = BulkAuctionForm()
        
        context = {
            'form': form,
            'title': 'Bulk Create Auctions',
        }
        return render(request, 'admin/auctions/auction/bulk_create.html', context)


# Add inlines for better grouping - pirms AuctionAdmin deklarācijas
class BidInline(admin.TabularInline):
    model = Bid
    extra = 0
    readonly_fields = ('user', 'amount', 'timestamp')
    can_delete = False
    
    def has_add_permission(self, request, obj=None):
        return False

class ParticipantInline(admin.TabularInline):
    model = AuctionParticipant
    extra = 0
    readonly_fields = ('user', 'registered_at', 'paid_fee', 'max_bid', 'loan_amount')
    can_delete = False
    
    def has_add_permission(self, request, obj=None):
        return False

@admin.register(Bid)
class BidAdmin(admin.ModelAdmin):
    list_display = ('get_user_wallet', 'auction', 'amount', 'timestamp')
    list_filter = ('auction', 'timestamp')
    search_fields = ('user__wallet_address', 'user__username', 'auction__title')
    
    def get_user_wallet(self, obj):
        """Display full wallet address without truncation"""
        if hasattr(obj.user, 'wallet_address') and obj.user.wallet_address:
            return obj.user.wallet_address
        return obj.user.username
    get_user_wallet.short_description = 'User Wallet'
    get_user_wallet.admin_order_field = 'user__wallet_address'

@admin.register(AuctionParticipant)
class AuctionParticipantAdmin(admin.ModelAdmin):
    list_display = ('user_wallet', 'auction', 'registered_at', 'paid_fee', 'max_bid', 'loan_amount', 'wallet_balance_at_registration', 'registration_count')
    list_filter = ('paid_fee', 'registered_at', 'auction')
    search_fields = ('user__wallet_address', 'user__username', 'auction__title')
    autocomplete_fields = ['user', 'auction']
    
    # Fields shown in add/edit form
    fieldsets = (
        (None, {
            'fields': ('user', 'auction')
        }),
        ('Payment & Bidding', {
            'fields': ('paid_fee', 'max_bid', 'loan_amount', 'wallet_balance_at_registration'),
            'description': 'Atzīmē "Paid fee" ja lietotājs ir samaksājis dalības maksu (piemēram, caur citu kanālu vai Telegram).'
        }),
        ('Info', {
            'fields': ('registered_at',),
            'classes': ('collapse',),
        }),
    )
    
    def get_readonly_fields(self, request, obj=None):
        """Make user and auction readonly only when editing existing record"""
        if obj:  # Editing existing object
            return ('user', 'auction', 'registered_at')
        return ('registered_at',)  # Adding new object - user/auction editable
    
    def user_wallet(self, obj):
        return obj.user.wallet_address or obj.user.username
    user_wallet.short_description = 'Wallet Address'
    
    def registration_count(self, obj):
        return AuctionParticipant.objects.filter(user=obj.user).count()
    registration_count.short_description = 'Total Registrations'
    
    def get_queryset(self, request):
        return super().get_queryset(request).select_related('user', 'auction')
    
    # Add custom filters
    class RegistrationCountFilter(admin.SimpleListFilter):
        title = 'Registration Count'
        parameter_name = 'reg_count'
        
        def lookups(self, request, model_admin):
            return (
                ('1', '1 time'),
                ('2-5', '2-5 times'),
                ('6-10', '6-10 times'),
                ('10+', 'More than 10'),
            )
        
        def queryset(self, request, queryset):
            if self.value() == '1':
                users = AuctionParticipant.objects.values('user').annotate(count=models.Count('user')).filter(count=1).values_list('user', flat=True)
                return queryset.filter(user__in=users)
            elif self.value() == '2-5':
                users = AuctionParticipant.objects.values('user').annotate(count=models.Count('user')).filter(count__gte=2, count__lte=5).values_list('user', flat=True)
                return queryset.filter(user__in=users)
            elif self.value() == '6-10':
                users = AuctionParticipant.objects.values('user').annotate(count=models.Count('user')).filter(count__gte=6, count__lte=10).values_list('user', flat=True)
                return queryset.filter(user__in=users)
            elif self.value() == '10+':
                users = AuctionParticipant.objects.values('user').annotate(count=models.Count('user')).filter(count__gt=10).values_list('user', flat=True)
                return queryset.filter(user__in=users)
    
    class WalletBalanceFilter(admin.SimpleListFilter):
        title = 'Wallet Balance at Registration'
        parameter_name = 'balance'
        
        def lookups(self, request, model_admin):
            return (
                ('0-1', '0-1 SOL'),
                ('1-5', '1-5 SOL'),
                ('5-10', '5-10 SOL'),
                ('10+', 'More than 10 SOL'),
            )
        
        def queryset(self, request, queryset):
            if self.value() == '0-1':
                return queryset.filter(wallet_balance_at_registration__gte=0, wallet_balance_at_registration__lt=1)
            elif self.value() == '1-5':
                return queryset.filter(wallet_balance_at_registration__gte=1, wallet_balance_at_registration__lt=5)
            elif self.value() == '5-10':
                return queryset.filter(wallet_balance_at_registration__gte=5, wallet_balance_at_registration__lt=10)
            elif self.value() == '10+':
                return queryset.filter(wallet_balance_at_registration__gte=10)
    
    list_filter = ('paid_fee', 'registered_at', 'auction', RegistrationCountFilter, WalletBalanceFilter)

@admin.register(NotificationSetting)
class NotificationSettingAdmin(admin.ModelAdmin):
    list_display = ('user', 'telegram_notifications', 'bid_notification_threshold')

@admin.register(AdminWallet)
class AdminWalletAdmin(admin.ModelAdmin):
    list_display = ('address', 'index', 'active', 'usage_count', 'last_used_at', 'created_at')
    list_filter = ('active', 'created_at')
    list_editable = ('active',)  # Allow editing active checkbox directly in list view
    search_fields = ('address',)
    ordering = ('index', 'id')
    actions = ['activate_wallets', 'deactivate_wallets']
    change_list_template = 'admin/adminwallet_changelist.html'
    
    def get_urls(self):
        urls = super().get_urls()
        custom_urls = [
            path('import-csv/', self.admin_site.admin_view(self.import_csv_view), name='adminwallet_import_csv'),
        ]
        return custom_urls + urls
    
    def import_csv_view(self, request):
        if request.method == 'POST':
            form = CSVImportForm(request.POST, request.FILES)
            if form.is_valid():
                csv_file = request.FILES['csv_file']
                decoded_file = csv_file.read().decode('utf-8')
                io_string = io.StringIO(decoded_file)
                reader = csv.reader(io_string)
                
                imported = 0
                skipped = 0
                errors = []
                
                # Get max existing index
                max_index = AdminWallet.objects.all().order_by('-index').first()
                next_index = (max_index.index + 1) if max_index else 0
                
                for row in reader:
                    if not row or not row[0].strip():
                        continue
                    address = row[0].strip()
                    
                    # Basic validation
                    if len(address) < 32:
                        errors.append(f"Invalid address (too short): {address}")
                        skipped += 1
                        continue
                    
                    # Check if exists
                    if AdminWallet.objects.filter(address=address).exists():
                        skipped += 1
                        continue
                    
                    # Create wallet
                    AdminWallet.objects.create(address=address, index=next_index, active=True)
                    next_index += 1
                    imported += 1
                
                self.message_user(request, f"Imported {imported} wallets, skipped {skipped}. Errors: {len(errors)}")
                if errors:
                    self.message_user(request, f"Errors: {', '.join(errors[:5])}", level='warning')
                
                return redirect('..')
        else:
            form = CSVImportForm()
        
        context = {
            'form': form,
            'title': 'Import Admin Wallets from CSV',
            'site_title': 'Import Wallets',
            'site_header': admin.site.site_header,
        }
        return render(request, 'admin/csv_import.html', context)
    
    def activate_wallets(self, request, queryset):
        count = queryset.update(active=True)
        self.message_user(request, f'Activated {count} wallet(s)')
    activate_wallets.short_description = "✓ Activate selected wallets"
    
    def deactivate_wallets(self, request, queryset):
        count = queryset.update(active=False)
        self.message_user(request, f'Deactivated {count} wallet(s)')
    deactivate_wallets.short_description = "✗ Deactivate selected wallets"

@admin.register(WalletRotationPointer)
class WalletRotationPointerAdmin(admin.ModelAdmin):
    list_display = ('current_index', 'last_rotation_at')
    
    def has_add_permission(self, request):
        # Only allow one instance
        return not WalletRotationPointer.objects.exists()
    
    def has_delete_permission(self, request, obj=None):
        return False

@admin.register(SimulationParticipant)
class SimulationParticipantAdmin(admin.ModelAdmin):
    list_display = ('wallet_address', 'auction', 'active', 'created_at')
    list_filter = ('auction', 'active')
    list_editable = ('active',)  # Allow editing active checkbox directly in list view
    search_fields = ('wallet_address', 'auction__title')
    actions = ['activate_participants', 'deactivate_participants']
    change_list_template = 'admin/simulationparticipant_changelist.html'
    
    def get_urls(self):
        urls = super().get_urls()
        custom_urls = [
            path('import-csv/', self.admin_site.admin_view(self.import_csv_view), name='simulationparticipant_import_csv'),
        ]
        return custom_urls + urls
    
    def import_csv_view(self, request):
        from .models import Auction
        if request.method == 'POST':
            csv_file = request.FILES.get('csv_file')
            
            if not csv_file:
                self.message_user(request, "Please provide CSV file", level='error')
                return redirect('..')
            
            decoded_file = csv_file.read().decode('utf-8')
            io_string = io.StringIO(decoded_file)
            reader = csv.reader(io_string)
            
            imported = 0
            skipped = 0
            
            for row in reader:
                if not row or not row[0].strip():
                    continue
                address = row[0].strip()
                
                if len(address) < 32:
                    skipped += 1
                    continue
                
                # Check if address already exists (without auction)
                if SimulationParticipant.objects.filter(wallet_address=address, auction__isnull=True).exists():
                    skipped += 1
                    continue
                
                # Create without auction
                SimulationParticipant.objects.create(wallet_address=address, auction=None, active=True)
                imported += 1
            
            self.message_user(request, f"Imported {imported} simulation participants, skipped {skipped}")
            return redirect('..')
        
        context = {
            'title': 'Import Simulation Participants from CSV',
            'site_title': 'Import Participants',
            'site_header': admin.site.site_header,
        }
        return render(request, 'admin/simulation_csv_import.html', context)
    
    def activate_participants(self, request, queryset):
        count = queryset.update(active=True)
        self.message_user(request, f'Activated {count} participant(s)')
    activate_participants.short_description = "✓ Activate selected participants"
    
    def deactivate_participants(self, request, queryset):
        count = queryset.update(active=False)
        self.message_user(request, f'Deactivated {count} participant(s)')
    deactivate_participants.short_description = "✗ Deactivate selected participants"

@admin.register(SimulationConfig)
class SimulationConfigAdmin(admin.ModelAdmin):
    list_display = ('auction', 'enabled', 'min_interval_seconds', 'max_interval_seconds', 'bid_probability', 'last_simulation_at')
    list_filter = ('enabled',)
    search_fields = ('auction__title',)
    actions = ['start_simulation_process', 'stop_simulation_process']

    def _pidfile_for(self, config):
        return f"/tmp/auction_sim_{config.auction.pk}.pid"

    def start_simulation_process(self, request, queryset):
        """Start the `run_simulation` management command in background for selected configs."""
        started = 0
        for config in queryset:
            pidfile = self._pidfile_for(config)
            if os.path.exists(pidfile):
                self.message_user(request, f"Simulation already running for auction {config.auction.pk}")
                continue

            if not config.enabled:
                self.message_user(request, f"Simulation for auction {config.auction.pk} is disabled; enable it first.")
                continue

            # Spawn background process
            interval = max(config.min_interval_seconds, 2)  # Use min_interval but ensure at least 2s
            cmd = [sys.executable, 'manage.py', 'run_simulation', f'--auction-id={config.auction.pk}', f'--interval={interval}']
            try:
                proc = subprocess.Popen(cmd, cwd=os.getcwd(), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                with open(pidfile, 'w') as f:
                    f.write(str(proc.pid))
                started += 1
                self.message_user(request, f"Started simulation for auction {config.auction.pk} (pid {proc.pid})")
            except Exception as e:
                self.message_user(request, f"Failed to start simulation for auction {config.auction.pk}: {e}")

        if started:
            self.message_user(request, f"Started {started} simulation process(es)")
    start_simulation_process.short_description = "Start simulation process (background)"

    def stop_simulation_process(self, request, queryset):
        """Stop background `run_simulation` processes for selected configs using PID files."""
        stopped = 0
        for config in queryset:
            pidfile = self._pidfile_for(config)
            if not os.path.exists(pidfile):
                self.message_user(request, f"No running simulation found for auction {config.auction.pk}")
                continue

            try:
                with open(pidfile) as f:
                    pid = int(f.read().strip())
            except Exception:
                pid = None

            if pid:
                try:
                    os.kill(pid, signal.SIGTERM)
                    # give process a moment to exit
                    time.sleep(0.3)
                except ProcessLookupError:
                    pass
                except Exception as e:
                    self.message_user(request, f"Error stopping pid {pid} for auction {config.auction.pk}: {e}")
                try:
                    os.remove(pidfile)
                except Exception:
                    pass
                stopped += 1
                self.message_user(request, f"Stopped simulation for auction {config.auction.pk} (pid {pid})")
            else:
                try:
                    os.remove(pidfile)
                except Exception:
                    pass
                self.message_user(request, f"Removed stale pidfile for auction {config.auction.pk}")

        if stopped:
            self.message_user(request, f"Stopped {stopped} simulation process(es)")
    stop_simulation_process.short_description = "Stop simulation process (background)"

@admin.register(PaymentTransaction)
class PaymentTransactionAdmin(admin.ModelAdmin):
    list_display = ('get_user_wallet', 'auction', 'transaction_type', 'amount_sol', 'verified', 'signature_short', 'created_at')
    list_filter = ('transaction_type', 'verified', 'created_at')
    search_fields = ('signature', 'from_address', 'to_address', 'user__wallet_address')
    readonly_fields = ('signature', 'from_address', 'to_address', 'amount_sol', 'verified', 'verified_at', 'created_at')
    
    def get_user_wallet(self, obj):
        if hasattr(obj.user, 'wallet_address') and obj.user.wallet_address:
            return obj.user.wallet_address
        return obj.user.username
    get_user_wallet.short_description = 'User Wallet'
    
    def signature_short(self, obj):
        return f"{obj.signature[:16]}..."
    signature_short.short_description = 'Signature'
