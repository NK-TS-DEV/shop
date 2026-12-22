from django.db import models
from django.db.models.functions import uuid


# Create your models here.



class Product(models.Model):
    name = models.CharField(max_length=100, null=False, blank=True)
    stock = models.IntegerField(default=0)



    def __str__(self):
        return self.name,self.stock

