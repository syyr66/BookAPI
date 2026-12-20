from rest_framework import generics, mixins, permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from .models import Book, Review
from .serializers import BookDetailSerializer, BookListSerializer, ReviewSerializer


class BookListAPIView(generics.ListAPIView):
    serializer_class = BookListSerializer

    def get_queryset(self):
        return (
            Book.objects
            .with_ratings()
            .select_related(
                'author'
            ).prefetch_related(
                'genres', 
            )
        )
    

class BookDetailAPIView(generics.RetrieveAPIView):
    serializer_class = BookDetailSerializer
    lookup_url_kwarg = 'book_id'

    def get_queryset(self):
        return Book.objects.with_details()


class BookViewSet(viewsets.GenericViewSet):
    queryset = Book.objects.all()

    @action(
            detail=True, 
            methods=['GET', 'POST'],
            serializer_class=ReviewSerializer,
            permission_classes=[permissions.IsAuthenticatedOrReadOnly]
    )
    def reviews(self, request, pk=None):
        book = self.get_object()
        if request.method == 'POST':
            review_serializer = self.get_serializer(
                data=request.data,
                context={**self.get_serializer_context(), 'target_book': book}
            )
            review_serializer.is_valid(raise_exception=True)
            review_serializer.save()
            return Response(review_serializer.data,
                            status=status.HTTP_201_CREATED)
        else:
            reviews = Review.objects.filter(target_book=book).select_related('reviewer')
            return Response(self.get_serializer(reviews, many=True).data)


class ReviewViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet
):
    queryset = Review.objects.all().select_related('reviewer')
    serializer_class = ReviewSerializer