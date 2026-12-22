from rest_framework import serializers

from Products.models import Product


class ProductSerializer(serializers.ModelSerializer):
    # Mirrors CheckConstraint(stock >= 0): reject bad input with 400
    # instead of letting the DB raise IntegrityError (500).
    stock = serializers.IntegerField(min_value=0)

    class Meta:
        model = Product
        fields = '__all__'
