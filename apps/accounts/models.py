from django.db import models
from django.contrib.auth.models import User
from django.utils import timezone
from django.conf import settings
import logging
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
import json
logger = logging.getLogger(__name__)

class UserProfile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='profile')
    phone = models.CharField(max_length=15, blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    def __str__(self):
        return f"{self.user.username}'s Profile"
    
    class Meta:
        verbose_name = 'User Profile'
        verbose_name_plural = 'User Profiles'


class YouTubeAccount(models.Model):
    # ...existing fields...
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='youtube_accounts')
    channel_id = models.CharField(max_length=255, unique=True)
    channel_title = models.CharField(max_length=255)
    access_token = models.TextField()
    refresh_token = models.TextField()
    token_expiry = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    def __str__(self):
        return f"{self.channel_title} - {self.user.username}"
    
    def is_token_expired(self):
        return timezone.now() >= self.token_expiry

    def get_credentials(self):
        """Reconstruct OAuth credentials from stored tokens"""
        if not self.access_token:
            return None
        
        creds_data = {
            'token': self.access_token,
            'refresh_token': self.refresh_token,
            'token_uri': 'https://oauth2.googleapis.com/token',
            'client_id': settings.GOOGLE_CLIENT_ID,
            'client_secret': settings.GOOGLE_CLIENT_SECRET,
    
        }
        
        creds = Credentials.from_authorized_user_info(creds_data)
        
        # Refresh token if expired
        if creds.expired and creds.refresh_token:
            try:
                creds.refresh(Request())
                # Update stored token
                self.access_token = creds.token
                self.save(update_fields=['access_token'])
            except Exception as e:
                logger.error(f"Failed to refresh YouTube credentials: {e}")
        
        return creds
    class Meta:
        verbose_name = 'YouTube Account'
        verbose_name_plural = 'YouTube Accounts'
