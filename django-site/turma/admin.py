from django.contrib import admin
from .models import (Interest, Student, Connection, Club, Membership, Event, EventComment,
                     Post, Listing, Thread, Message, Notification, NotificationSettings)

# Register your models here.
admin.site.register(Interest)
admin.site.register(Student)
admin.site.register(Connection)
admin.site.register(Club)
admin.site.register(Membership)
admin.site.register(Event)
admin.site.register(EventComment)
admin.site.register(Post)
admin.site.register(Listing)
admin.site.register(Thread)
admin.site.register(Message)
admin.site.register(Notification)
admin.site.register(NotificationSettings)
