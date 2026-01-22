from django.db import models
from django.conf import settings
from decimal import Decimal

class Auction(models.Model):
    title = models.CharField(max_length=200)
    description = models.TextField()
    image = models.ImageField(upload_to='auction_images/', null=True, blank=True)  # Optional auction image
    starting_price = models.DecimalField(max_digits=10, decimal_places=2, default=0.01)  # In SOL
    bid_step = models.DecimalField(max_digits=10, decimal_places=2, default=0.01)  # In SOL
    registration_fee = models.DecimalField(max_digits=10, decimal_places=2, default=0.01)  # In SOL
    items_count = models.PositiveIntegerField(default=1, help_text="Number of items being auctioned (for price-per-item calculation)")
    start_time = models.DateTimeField()
    end_time = models.DateTimeField()
    is_active = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.title

    @property
    def current_highest_bid(self):
        highest_bid = self.bids.order_by('-amount').first()
        return highest_bid.amount if highest_bid else self.starting_price

    @property
    def next_bid_amount(self):
        return self.current_highest_bid + self.bid_step

class Bid(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    auction = models.ForeignKey(Auction, related_name='bids', on_delete=models.CASCADE)
    amount = models.DecimalField(max_digits=10, decimal_places=2)  # In SOL
    timestamp = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-timestamp']

    def __str__(self):
        return f"{self.user} bid {self.amount} on {self.auction}"

class AuctionParticipant(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    auction = models.ForeignKey(Auction, on_delete=models.CASCADE)
    registered_at = models.DateTimeField(auto_now_add=True)
    paid_fee = models.BooleanField(default=False)
    max_bid = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)  # For auto-bidding
    loan_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)  # Loan credit in SOL
    wallet_balance_at_registration = models.DecimalField(max_digits=10, decimal_places=9, null=True, blank=True)  # SOL balance when registered

    class Meta:
        unique_together = ('user', 'auction')

    def __str__(self):
        return f"{self.user} in {self.auction}"

class NotificationSetting(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    telegram_notifications = models.BooleanField(default=False)
    bid_notification_threshold = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0.5'))  # Stop notifying if bid exceeds this

    def __str__(self):
        return f"Settings for {self.user}"

class AdminWallet(models.Model):
    """Admin wallet addresses for receiving payments (registration fees, loans)"""
    address = models.CharField(max_length=100, unique=True, help_text="Solana wallet address")
    index = models.IntegerField(default=0, help_text="Order in rotation sequence")
    active = models.BooleanField(default=True, help_text="Include in rotation")
    created_at = models.DateTimeField(auto_now_add=True)
    last_used_at = models.DateTimeField(null=True, blank=True)
    usage_count = models.IntegerField(default=0, help_text="Number of times this address was used")
    
    class Meta:
        ordering = ['index', 'id']
        verbose_name = "Admin Wallet"
        verbose_name_plural = "Admin Wallets"
    
    def __str__(self):
        return f"{self.address[:8]}...{self.address[-4:]} (#{self.index})"

class WalletRotationPointer(models.Model):
    """Singleton model to track current position in wallet rotation"""
    current_index = models.IntegerField(default=0)
    last_rotation_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        verbose_name = "Wallet Rotation Pointer"
    
    def __str__(self):
        return f"Current rotation index: {self.current_index}"

class SimulationParticipant(models.Model):
    """Addresses for auction simulation (participate without fees)"""
    wallet_address = models.CharField(max_length=100, unique=True)
    auction = models.ForeignKey(Auction, on_delete=models.CASCADE, related_name='simulation_participants', null=True, blank=True)
    active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        ordering = ['id']
        verbose_name = "Simulation Participant"
        verbose_name_plural = "Simulation Participants"
    
    def __str__(self):
        return f"{self.wallet_address[:8]}... for {self.auction}"

class SimulationConfig(models.Model):
    """Configuration for auction simulation"""
    auction = models.OneToOneField(Auction, on_delete=models.CASCADE, related_name='simulation_config')
    enabled = models.BooleanField(default=False)
    min_interval_seconds = models.IntegerField(default=60, help_text="Minimum time between simulated bids")
    max_interval_seconds = models.IntegerField(default=360, help_text="Maximum time between simulated bids")
    bid_probability = models.FloatField(default=0.8, help_text="Probability (0-1) that a simulation will bid")
    last_simulation_at = models.DateTimeField(null=True, blank=True)
    
    class Meta:
        verbose_name = "Simulation Config"
        verbose_name_plural = "Simulation Configs"
    
    def __str__(self):
        return f"Simulation for {self.auction}"

class PaymentTransaction(models.Model):
    """Record of on-chain payment transactions"""
    TRANSACTION_TYPE_CHOICES = [
        ('registration', 'Registration Fee'),
        ('loan', 'Loan Payment'),
    ]
    
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    auction = models.ForeignKey(Auction, on_delete=models.CASCADE)
    transaction_type = models.CharField(max_length=20, choices=TRANSACTION_TYPE_CHOICES)
    signature = models.CharField(max_length=200, unique=True, help_text="Solana transaction signature")
    from_address = models.CharField(max_length=100)
    to_address = models.CharField(max_length=100)
    amount_sol = models.DecimalField(max_digits=10, decimal_places=9)
    verified = models.BooleanField(default=False)
    verified_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        ordering = ['-created_at']
        verbose_name = "Payment Transaction"
        verbose_name_plural = "Payment Transactions"
    
    def __str__(self):
        return f"{self.transaction_type} - {self.signature[:8]}..."
