from rest_framework import serializers
from .models import Auction, Bid
from django.utils import timezone

class AuctionSerializer(serializers.ModelSerializer):
    current_highest_bid = serializers.SerializerMethodField()
    next_bid_amount = serializers.SerializerMethodField()
    time_left = serializers.SerializerMethodField()
    status = serializers.SerializerMethodField()
    
    class Meta:
        model = Auction
        fields = ['id', 'title', 'description', 'image', 'starting_price', 'bid_step', 'registration_fee', 'start_time', 'end_time', 'is_active', 'created_at', 'current_highest_bid', 'next_bid_amount', 'time_left', 'status']
    
    def get_current_highest_bid(self, obj):
        return obj.current_highest_bid
    
    def get_next_bid_amount(self, obj):
        return obj.next_bid_amount
    
    def get_time_left(self, obj):
        now = timezone.now()
        if obj.end_time > now:
            delta = obj.end_time - now
            total_seconds = int(delta.total_seconds())
            days = total_seconds // 86400
            hours = (total_seconds % 86400) // 3600
            minutes = (total_seconds % 3600) // 60
            seconds = total_seconds % 60
            
            if days > 0:
                return f"{days}d {hours:02d}:{minutes:02d}:{seconds:02d}"
            elif hours > 0:
                return f"{hours:02d}:{minutes:02d}:{seconds:02d}"
            else:
                return f"{minutes:02d}:{seconds:02d}"
        return "Ended"
    
    def get_status(self, obj):
        now = timezone.now()
        if not obj.is_active:
            return 'Inactive'
        elif obj.end_time < now:
            return 'Ended'
        elif obj.start_time > now:
            return 'Upcoming'
        else:
            return 'Active'

class BidSerializer(serializers.ModelSerializer):
    class Meta:
        model = Bid
        fields = ['id', 'auction', 'bidder', 'amount', 'timestamp']