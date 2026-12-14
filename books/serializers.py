from rest_framework import serializers

from .models import Book


class BookSerializer(serializers.ModelSerializer):
    # Validators (isbn, pub_date, price >= 0) are defined once on the model
    # and copied automatically by ModelSerializer — only messages are customised here.
    class Meta:
        model = Book
        fields = "__all__"
        read_only_fields = ['created_at', 'updated_at']
        extra_kwargs = {
            "price": {
                "error_messages": {
                    "min_value": "Price can not be a negative number"
                },
            },
            "status": {
                "error_messages": {
                    "invalid_choice": "Invalid status. Choose from: available, out_of_stock, in_repair"
                }
            },
        }


class ReviewSerializer(serializers.ModelSerializer):
    pass
