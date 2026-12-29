from rest_framework import mixins, permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from .models import Book, Review
from .permissions import IsBookAuthorOrAdmin
from .serializers import (
    BookDetailSerializer,
    BookListSerializer,
    BookStatusSerializer,
    BookWriteSerializer,
    ReviewSerializer,
)


class BookViewSet(viewsets.ModelViewSet):
    queryset = Book.objects.all()
    serializer_class = BookWriteSerializer
    permission_classes = [IsBookAuthorOrAdmin]

    def get_serializer_class(self):
        if self.action == 'list':
           return BookListSerializer
        if self.action == 'retrieve':
            return BookDetailSerializer
        return super().get_serializer_class()

    def get_queryset(self):
        qs = Book.objects.visible_to(self.request.user)
        if self.action in ('list', 'retrieve'):
            return qs.with_author_and_genres(
                include_books_count=self.action == 'retrieve'
            )
        return qs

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

    @action(
        detail=True, 
        methods=['POST'],
        serializer_class=BookStatusSerializer,
        url_path="set-status"
    )
    def set_status(self, request, pk=None):
        book = self.get_object()
        serializer = self.get_serializer(instance=book, data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)


class ReviewViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet
):
    queryset = Review.objects.all()
    serializer_class = ReviewSerializer

    def get_queryset(self):
        visible_books = Book.objects.visible_to(self.request.user)
        return Review.objects.filter(target_book__in=visible_books).select_related('reviewer')