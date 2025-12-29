from django.urls import path
from . import views
from django.http import JsonResponse

app_name = 'auctions'

urlpatterns = [
    path('', views.home, name='home'),
    path('auctions/', views.auction_list, name='auction_list'),
    path('auction/<int:pk>/', views.auction_detail, name='auction_detail'),
    # path('auctions/', views.AuctionListCreateView.as_view(), name='api_auction_list'),
    path('auctions/<int:pk>/', views.AuctionDetailView.as_view(), name='api_auction_detail'),
    path('bids/', views.BidCreateView.as_view(), name='api_bid_create'),
    path('login/', views.wallet_login, name='wallet_login'),
    path('telegram_auth/', views.telegram_auth, name='telegram_auth'),
    path('wallet_logout/', views.wallet_logout, name='wallet_logout'),
    path('wallet_status/', views.wallet_status, name='wallet_status'),
    path('register/<int:auction_id>/', views.register_for_auction, name='register_auction'),
    path('bid/<int:auction_id>/', views.place_bid, name='place_bid'),
    path('take_loan/<int:auction_id>/', views.take_loan, name='take_loan'),
    path('update_max_bid/<int:auction_id>/', views.update_max_bid, name='update_max_bid'),
    path('participant_data/<int:auction_id>/', views.get_participant_data, name='participant_data'),
    path('next_admin_wallet/', views.next_admin_wallet, name='next_admin_wallet'),
    path('payment_status/<str:signature>/', views.payment_status, name='payment_status'),
    path('link_telegram/', views.link_telegram, name='link_telegram'),
    path('test/', lambda r: JsonResponse({'test': 'ok'}), name='test'),
]