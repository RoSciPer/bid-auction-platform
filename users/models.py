from django.contrib.auth.models import AbstractUser
from django.db import models

class User(AbstractUser):
    wallet_address = models.CharField(max_length=44, unique=True, blank=True, null=True)  # Solana address is 44 chars
    telegram_id = models.CharField(max_length=20, blank=True, null=True, unique=True)

    def __str__(self):
        return self.username or self.wallet_address
