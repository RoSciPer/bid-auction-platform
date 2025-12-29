from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.db import models
from .models import User


class HasWalletFilter(admin.SimpleListFilter):
    title = 'Has Wallet'
    parameter_name = 'has_wallet'
    
    def lookups(self, request, model_admin):
        return (
            ('yes', 'Yes'),
            ('no', 'No'),
        )
    
    def queryset(self, request, queryset):
        if self.value() == 'yes':
            return queryset.exclude(wallet_address__isnull=True).exclude(wallet_address='')
        elif self.value() == 'no':
            return queryset.filter(models.Q(wallet_address__isnull=True) | models.Q(wallet_address=''))


class HasTelegramFilter(admin.SimpleListFilter):
    title = 'Has Telegram'
    parameter_name = 'has_telegram'
    
    def lookups(self, request, model_admin):
        return (
            ('yes', 'Yes'),
            ('no', 'No'),
        )
    
    def queryset(self, request, queryset):
        if self.value() == 'yes':
            return queryset.exclude(telegram_id__isnull=True).exclude(telegram_id='')
        elif self.value() == 'no':
            return queryset.filter(models.Q(telegram_id__isnull=True) | models.Q(telegram_id=''))


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = ('username', 'wallet_address_short', 'telegram_id', 'registration_count', 'has_wallet', 'has_telegram', 'date_joined')
    list_filter = ('date_joined', HasWalletFilter, HasTelegramFilter)
    search_fields = ('username', 'wallet_address', 'telegram_id', 'email')
    
    fieldsets = BaseUserAdmin.fieldsets + (
        ('Blockchain Info', {'fields': ('wallet_address', 'telegram_id')}),
    )
    
    def wallet_address_short(self, obj):
        if obj.wallet_address:
            return f"{obj.wallet_address[:8]}...{obj.wallet_address[-4:]}"
        return '-'
    wallet_address_short.short_description = 'Wallet'
    
    def registration_count(self, obj):
        from auctions.models import AuctionParticipant
        return AuctionParticipant.objects.filter(user=obj).count()
    registration_count.short_description = 'Registrations'
    
    def has_wallet(self, obj):
        return bool(obj.wallet_address)
    has_wallet.boolean = True
    has_wallet.short_description = 'Has Wallet'
    
    def has_telegram(self, obj):
        return bool(obj.telegram_id)
    has_telegram.boolean = True
    has_telegram.short_description = 'Has Telegram'
    
    def get_queryset(self, request):
        return super().get_queryset(request)

