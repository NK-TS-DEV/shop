from django.db import models



class Product(models.Model):
    name = models.CharField(max_length=100)
    stock = models.IntegerField(default=0)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(stock__gte=0),
                name="product_stock_gte_0",
            )
        ]