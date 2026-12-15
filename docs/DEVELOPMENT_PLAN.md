# BookAPI — Development Plan (from current state to production-ready)

## Context
A pet project to practise junior Django/DRF topics: ModelSerializer, custom validation, ModelViewSet, router, `@action`, registration, JWT auth, custom permissions, django-filter filtering, search, ordering, pagination, a uniform error format with correct status codes, and pytest testing. The domain is a book store API. Models exist in [books/models.py](../books/models.py): `AuthorProfile`, `User(AbstractUser)` (with an optional `author_profile` and an `is_author` property), `Book` (with ISBN and pub_date validators and a status enum) and `Review` (one per user per book). There is also a basic `BookViewSet` and a router.

**New requirements:** semantic (meaning-based) search over the catalogue, and personalised book recommendations powered by Claude. Neither needs the full text of books: semantic search runs on metadata plus a short description/blurb per book, and recommendations build on the user's ratings and reviews.

**Problems in the current code that must be fixed first:**
1. `AUTH_USER_MODEL` is not set, so Django still uses `auth.User`. Your custom `User` is ignored, and `Review.reviewer` points to the wrong table.
2. The migrations don't match the models. `0001` creates `Author`, not `AuthorProfile`, and there is no `User` migration.
3. `rest_framework` is missing from `INSTALLED_APPS`. The venv also has a fake package, `django-rest-framework 0.1.0`. Remove it; the real one is `djangorestframework`.
4. `BookSerializer` repeats validators that ModelSerializer already copies from the model, so they run twice. It also uses `fields="__all__"`, and `updated_at` is writable.
5. There's no git repo, no requirements file, and the SECRET_KEY is written into settings. `ReviewSerializer` is a stub, and the tests are empty.

**End goal:** a versioned `/api/v1/` REST API with JWT auth, role-based permissions, a rich book catalogue (filter, search, sort, paginate), semantic search, Claude-powered recommendations, reviews with ratings, consistent JSON errors, ≥90% test coverage, OpenAPI docs, Docker, CI and a deployment.

---

## Target architecture

```
bookapi/
├── config/
│   ├── settings/ base.py · dev.py · prod.py · test.py
│   ├── urls.py                 # /admin/, /api/v1/, /api/schema/, /api/docs/
│   └── wsgi.py / asgi.py
├── users/                      # User, AuthorProfile, registration, JWT, /me
│   ├── models.py serializers.py views.py urls.py permissions.py admin.py
├── books/                      # Book, Genre, Review, catalogue endpoints
│   ├── models.py validators.py serializers.py views.py urls.py
│   ├── filters.py permissions.py admin.py signals.py
│   ├── demo_data/seed_catalogue.json   # public-domain classics with blurbs, for seed_data
│   └── management/commands/seed_data.py
├── discovery/                  # semantic search + recommendations (services, no models)
│   ├── embeddings.py           # EmbeddingProvider interface: Voyage / local / fake
│   ├── llm.py                  # thin Anthropic client wrapper (timeouts, structured output)
│   ├── search.py               # semantic + hybrid search queries
│   ├── recommender.py          # taste profile → candidates → Claude rerank → validate
│   ├── serializers.py views.py urls.py
│   └── management/commands/reembed_books.py
├── core/                       # shared code, no models
│   ├── exceptions.py           # custom exception handler + domain exceptions
│   ├── pagination.py
│   └── permissions.py          # generic permissions (IsAdminOrReadOnly, IsOwnerOrReadOnly)
├── tests/                      # pytest: conftest.py, factories.py, users/, books/, discovery/, core/
├── requirements/ base.txt · dev.txt · prod.txt
├── Dockerfile · docker-compose.yml · .env.example · pytest.ini · pyproject.toml (ruff)
└── .github/workflows/ci.yml
```

### Roles
| Role | How it's determined | Can do |
|---|---|---|
| Anonymous | no token | read books, authors, genres, reviews; semantic search; register; obtain a token |
| Reader | authenticated user | + create/edit/delete **own** reviews, view/edit own profile, get recommendations |
| Author | `user.is_author` (has `author_profile`) | + edit **own** books and own AuthorProfile; can't review own books |
| Admin/staff | `is_staff` | full CRUD on everything; change book status; link users to author profiles; trigger re-embedding |

### Endpoint map (`/api/v1/`)
| Endpoint | Methods | Notes |
|---|---|---|
| `auth/register/` | POST | 201 + user data (no password) |
| `auth/token/` · `auth/token/refresh/` · `auth/token/blacklist/` | POST | SimpleJWT; blacklist = logout |
| `users/me/` | GET, PATCH | `@action(detail=False)` on `UserViewSet` |
| `authors/` | CRUD | ModelViewSet; write = admin; author may PATCH own |
| `authors/{id}/books/` | GET | `@action(detail=True)`, paginated |
| `genres/` | CRUD | write = admin; lookup by `slug` |
| `books/` | CRUD | filter/search/order/paginate; write = admin or the book's author |
| `books/{id}/reviews/` | GET, POST | `@action(detail=True, methods=[get, post])` |
| `books/{id}/set-status/` | POST | `@action`, admin only, validates transition |
| `books/top-rated/` | GET | `@action(detail=False)`, annotated avg rating |
| `books/{id}/similar/` | GET | `@action(detail=True)`, nearest neighbours by embedding |
| `search/semantic/` | GET | `?q=...` + all `BookFilter` params; paginated; anonymous allowed |
| `recommendations/` | GET | authenticated; Claude-reranked picks with a reason each; cached |
| `reviews/` · `reviews/{id}/` | GET, PATCH, DELETE | owner or admin may edit/delete |

---

## Phase 0 — Project hygiene & foundations
1. `git init`. Add a `.gitignore` covering venv, `__pycache__`, `db.sqlite3`, `.env`, `.coverage` and `htmlcov`. Commit the current state as the baseline.
2. In the venv, run `pip uninstall django-rest-framework` (the fake package), then install the real packages:
   `djangorestframework djangorestframework-simplejwt django-filter django-countries django-environ drf-spectacular psycopg[binary] pgvector`
   and the dev tools: `pytest pytest-django pytest-cov factory-boy ruff pre-commit`.
   Pin them in `requirements/{base,dev,prod}.txt`. (The AI packages, `voyageai`/`sentence-transformers` and `anthropic`, are added in Phases 8 and 9.)
3. **Use PostgreSQL from the start, not SQLite.** Semantic search needs the pgvector extension, and switching databases later means another migration reset. Add a minimal `docker-compose.yml` with only a `db` service using the `pgvector/pgvector:pg16` image, and run Django locally against it. The full `web` service comes in Phase 12.
4. Settings:
   - Add `rest_framework`, `rest_framework_simplejwt.token_blacklist`, `django_filters` and `drf_spectacular` to `INSTALLED_APPS`.
   - Set `AUTH_USER_MODEL = "users.User"`.
   - Move SECRET_KEY, DEBUG, ALLOWED_HOSTS and DATABASE_URL into `.env` using django-environ, and commit a `.env.example`.
5. Create a `users` app and move `User` and `AuthorProfile` into it. Accounts are a separate concern from the catalogue, and this is the cheapest moment to do it, because we're resetting migrations anyway.
6. **Reset migrations.** Delete `db.sqlite3` and `books/migrations/000*.py`, then run `makemigrations users books` and `migrate` against Postgres. A custom user model must be in the very first migration; that's why the reset is needed.
7. Register all models in the admin (`list_display`, `search_fields`, `list_filter`). Use `UserAdmin` for `User`. Create a superuser.
8. Use `/api/v1/` as the URL prefix and include `users.urls` and `books.urls` under it.
9. Dev tooling: ruff (config in `pyproject.toml`) with a local pre-commit hook, and **django-silk** for profiling requests and SQL. Silk is installed only from `requirements/dev.txt` and loads only when `DEBUG=True` and `ENABLE_SILK=True`. It is never loaded under pytest, because it writes its own rows on every request and would break query-count tests. Access is staff-only, since silk stores full request bodies, passwords included. It moves into `settings/dev.py` when the settings are split in Phase 12.

✅ Done when: `python manage.py check` is clean, the admin works on Postgres, and `GET /api/v1/books/` returns `[]`.

## Phase 1 — Domain model refinement
- **Add a `Genre`** model (`name`, unique `slug`) and a `Book.genres` M2M field. This gives filtering practice on M2M and `SlugRelatedField` practice.
- **Add `Book.description`** (`TextField`, the publisher's blurb, a paragraph or two). This is the main input for semantic search and recommendations; full book texts are **not** stored.
- **Review.rating:** consider `PositiveSmallIntegerField` with 1–5 validators instead of `Decimal(3,2)` (a simpler UX). Either works. Keep a DB `CheckConstraint` for the range alongside the existing `UniqueConstraint`.
- Add a DB `CheckConstraint(price >= 0)` on Book. Validators alone don't protect the DB.
- Add `Meta.ordering` to Review (`-created_at`). Add `db_index` on `Book.title`. Remove the unused `ValidationError` import.
- Write a `seed_data` management command. You'll need it to see filtering, pagination, semantic search and recommendations working.
  - **Descriptions must be realistic.** Lorem ipsum blurbs make semantic search look broken. The catalogue comes from a hand-written JSON fixture, `books/demo_data/seed_catalogue.json`: ~77 public-domain classics by ~60 authors across 10 genres, each with its own blurb, so queries like "cozy mystery in a small village" have something to find. There are no Faker filler books, because their blurbs would pollute search results.
  - Seed reviews so that some users have clear tastes (e.g. `fantasy_fan` rates fantasy 4–5 and romance 1–2). You'll need them to check that recommendations make sense. About 40 casual readers add random reviews around a per-book quality, so top-rated lists look plausible.
  - It writes rows with the ORM, not factory_boy, so it needs no dev dependencies and can run in production.
  - **Safe on a demo deployment.** Seeded users have unusable passwords. With `DEBUG=False` the command requires `--allow-prod`. Seeded rows are recognised by the users' `@seed.example.com` email domain, so `--clear` (re-seed) and `--clear-only` never touch real accounts or their books. Clear and seed run in one transaction, and `--seed N` makes the data reproducible.

## Phase 2 — Serializers & custom validation (ModelSerializer)
`books/serializers.py`:
- `GenreSerializer` and `AuthorProfileSerializer`. The second shows `origin_country` as code + name and has a `books_count` from an annotation.
- `BookListSerializer`: a light version with `author` as a nested short form, `genres` as slugs, and `avg_rating`/`reviews_count` as read-only fields filled by queryset annotations.
- `BookDetailSerializer`: the full version with nested author, genres and `description`.
- `BookWriteSerializer`:
  - Fields: `author` (PK), `genres` (`SlugRelatedField(many=True)`), `description`.
  - List fields explicitly; `created_at`/`updated_at` are read-only. The embedding is never exposed or writable through the API.
  - **Drop the duplicate validators** (the model's validators are applied automatically). Keep only the custom `error_messages`.
- Custom validation exercises:
  - `validate_isbn` should normalize the value (strip hyphens and spaces), then validate the ISBN-13 **checksum**, not just its length.
  - `validate_title` strips whitespace and rejects empty strings.
  - `validate_description` strips whitespace and enforces a sensible length (e.g. 50–2000 characters).
  - Object-level `validate()`: a book with status `available` must have `price > 0`, and `pub_date` can't be before the author's… (pick a rule). Show an example with `non_field_errors`.
  - An author (non-staff) may only create books for their own `author_profile`. Enforce this in `validate_author` using `self.context["request"]`.
- `ReviewSerializer`:
  - `reviewer = HiddenField(default=CurrentUserDefault())`, plus a read-only `reviewer_username`. `target_book` is set from the URL in `perform_create`.
  - Validation: a user can't review a book they wrote, and only one review per book. Check the second in `validate()` and give a clear message; the `UniqueConstraint` remains as the DB safety net.
  - `comment` must be at least 10 characters, and the rating must be in range.
- Wire it up in the viewset: `get_serializer_class()` picks the list, detail or write serializer by `self.action`.

## Phase 3 — Viewsets, routers, `@action`
- `BookViewSet(ModelViewSet)`:
  - `get_queryset()` uses `select_related("author")`, `prefetch_related("genres")` and `.annotate(avg_rating=Avg("reviews__rating"), reviews_count=Count("reviews", distinct=True))`. This avoids N+1 queries.
  - Actions:
    - `reviews` (GET: paginated list; POST: create)
    - `set_status` (POST, admin; validates the new status with a tiny serializer)
    - `top_rated` (detail=False: books with ≥N reviews, ordered by avg_rating)
- `AuthorProfileViewSet` (+ `books` action), `GenreViewSet` (`lookup_field="slug"`), and `ReviewViewSet` (no `create`; creation goes through the book action). Use the mixins `List/Retrieve/Update/Destroy` + `GenericViewSet`. This is good practice composing mixins instead of using a full ModelViewSet.
- Use a `DefaultRouter` per app; set `url_path="set-status"` / `"top-rated"` on the actions so the URLs use hyphens.
- Check every route in the browsable API.

## Phase 4 — Registration & JWT authentication
- In `users`:
  - `RegisterSerializer`: `username`, `email`, `password` and `password2` (write_only).
    - `validate_email`: lowercase it and check case-insensitive uniqueness.
    - `validate`: the passwords must match, then run `django.contrib.auth.password_validation.validate_password`.
    - `create()` uses `User.objects.create_user`.
  - `RegisterView(CreateAPIView)` with `AllowAny` and a scoped throttle.
  - Optionally return tokens along with the 201 response.
- SimpleJWT settings: access token lifetime 15 min, refresh 7 days, `ROTATE_REFRESH_TOKENS=True`, `BLACKLIST_AFTER_ROTATION=True`.
  - Routes: `TokenObtainPairView` (optionally subclassed to add `username` and `is_author` claims), `TokenRefreshView`, `TokenBlacklistView` (logout).
- `REST_FRAMEWORK["DEFAULT_AUTHENTICATION_CLASSES"]` = JWT, plus Session (only so the browsable API works in dev).
- `UserViewSet` with a `me` action (GET/PATCH via `UserSerializer`, with `email` and `username` editable and `is_author` read-only).

## Phase 5 — Custom permissions
`core/permissions.py` + `books/permissions.py`:
- `IsAdminOrReadOnly`: `SAFE_METHODS` for everyone, writes only for `is_staff`. Use it for genres and authors.
- `IsOwnerOrReadOnly` (`has_object_permission`: `obj.reviewer == request.user`) or admin. Use it for reviews.
- `IsBookAuthorOrAdmin`: create needs `is_author` or staff, and object writes need `obj.author_id == request.user.author_profile_id` or staff.
- Use `get_permissions()` to give each action its own permissions (e.g. `set_status` → `IsAdminUser`, `reviews` POST → `IsAuthenticated`).
- Default to `IsAuthenticatedOrReadOnly` globally.
- Key point to understand: the difference between 401 and 403. A request with no or invalid credentials gets 401 (JWT sends `WWW-Authenticate`). An authenticated request that isn't allowed gets 403.

## Phase 6 — Filtering, searching, sorting, pagination
- `books/filters.py` → `BookFilter(FilterSet)`:
  - `price_min`/`price_max` (`NumberFilter`, gte/lte)
  - `status` (`ChoiceFilter`, or `MultipleChoiceFilter` for `?status=available&status=in_repair`)
  - `author` (id)
  - `genre` (slug, M2M with `distinct=True`)
  - `published_after`/`published_before` (DateFilter)
  - `year`
  - `min_rating`: filter on the annotated `avg_rating` with a `method=`
  - `has_reviews` (BooleanFilter)
- `SearchFilter`: `search_fields = ["title", "isbn", "author__name", "author__surname", "genres__name"]`. Try the `^`/`=` prefixes. This keyword search stays; semantic search (Phase 8) is a separate endpoint that reuses `BookFilter`.
- `OrderingFilter`: `ordering_fields = ["price", "pub_date", "title", "created_at", "avg_rating", "reviews_count"]`, default `-created_at`.
- Review filters: `rating`, `min_rating`, `reviewer`; ordering by `rating`/`created_at`.
- `core/pagination.py` → `StandardPagination(PageNumberPagination)`: `page_size=20`, `page_size_query_param="page_size"`, `max_page_size=100`. Override `get_paginated_response` to return `{count, total_pages, page, page_size, next, previous, results}`. Optionally add a `CursorPagination` for reviews to learn the difference.
- Set `DEFAULT_FILTER_BACKENDS` and `DEFAULT_PAGINATION_CLASS` globally.

## Phase 7 — Uniform error format & correct statuses
- `core/exceptions.py` → `custom_exception_handler(exc, context)` is registered in `EXCEPTION_HANDLER`. Every error has this shape:
  ```json
  {"error": {"status": 400, "code": "validation_error", "message": "Invalid input.", "details": {"isbn": ["Invalid ISBN checksum."]}}}
  ```
  - It calls DRF's `exception_handler` first, then reshapes the response. `code` comes from `exc.get_codes()` / `default_code`.
  - It converts Django `ValidationError` → 400, `Http404`/`ObjectDoesNotExist` → 404, and `IntegrityError` → 409 (e.g. duplicate review, a race on a unique ISBN). Anything unhandled is logged and returns 500 with a generic message (when DEBUG is off).
- Domain exceptions: `ConflictError(APIException)` with `status_code=409`, `InvalidStatusTransition` (400 or 409), and `UpstreamServiceUnavailable` (503, used in Phases 8–9 when the embeddings provider is down and there is no fallback).
- JSON `handler404`/`handler500` in `config/urls.py` so non-DRF URLs don't return HTML.
- Status-code checklist to verify:
  - 200 GET/PATCH, 201 POST, 204 DELETE
  - 400 validation, 401 no/invalid token, 403 not allowed, 404 missing, 405 wrong method
  - 409 conflict, 415 bad content type, 429 throttled, 503 upstream unavailable
- Throttling: `AnonRateThrottle` 100/hour, `UserRateThrottle` 1000/hour, a scoped `register`/`token` limit of 5/min, and the AI scopes from Phases 8–9 (`semantic_search`, `recommendations`).

## Phase 8 — Semantic search (embeddings + pgvector)
**Concept:** each book's text (title, author, genres, description) is turned into an embedding, a vector that captures its meaning. A search query is embedded the same way, and the closest book vectors are the results. "A cozy mystery in a small village" finds matching books even if none of them contain the word "cozy".

- **Embeddings provider.** Claude doesn't produce embeddings; Anthropic doesn't offer an embedding model and points to Voyage AI. Pick one:
  - **Voyage AI** (`voyageai` package): hosted, high quality, needs `VOYAGE_API_KEY`. Use `input_type="document"` for books and `"query"` for search queries.
  - **sentence-transformers** (e.g. `all-MiniLM-L6-v2`, 384 dims): local and free, but a much heavier Docker image.
  - Either way, put it behind `discovery/embeddings.py` → an `EmbeddingProvider` interface (`embed_documents(texts)`, `embed_query(text)`) chosen by the `EMBEDDING_PROVIDER` setting. Add a `FakeEmbeddingProvider` (deterministic hash → vector) for tests and offline dev.
- **Model & DB:**
  - A migration with `pgvector.django.VectorExtension()` (runs `CREATE EXTENSION vector`).
  - `Book.embedding = VectorField(dimensions=EMBEDDING_DIM, null=True, editable=False)`, plus `Book.embedding_updated_at` and `Book.embedding_source_hash`. The hash lets you skip re-embedding when nothing relevant changed.
  - An `HnswIndex` on `embedding` with `opclasses=["vector_cosine_ops"]`.
  - `Book.embedding_text()` builds the text that gets embedded, e.g. `"{title} by {author}. Genres: {genres}. {description}"`. Keep it in one place so documents and the reindex command always match.
- **Keeping embeddings fresh:**
  - A `post_save` signal on Book, plus `m2m_changed` on `Book.genres`, re-embeds the book when the source hash changes. Use `transaction.on_commit` so a rolled-back save doesn't call the API. (Moving this to a Celery task is a Phase 13 stretch goal.)
  - Management command `reembed_books [--all] [--batch-size 64]`: backfills missing or stale embeddings, sending books in batches. Run it after `seed_data`.
  - If the provider fails on save, log it and leave the embedding stale. Saving a book must never fail because of the embeddings API.
- **Endpoints:**
  - `GET /api/v1/search/semantic/?q=...`:
    - `q` is required (3–300 chars) → 400 in the uniform format otherwise.
    - Embed the query, apply `BookFilter` first (genre, price, status…), then `.exclude(embedding=None).annotate(distance=CosineDistance("embedding", query_vec)).order_by("distance")`.
    - Optional `max_distance` cut-off so nonsense queries return few results instead of the "least bad" 20.
    - Paginated with `StandardPagination`; each result includes a `score` (`1 - distance`).
    - Provider down → 503 `UpstreamServiceUnavailable` (or fall back to keyword `SearchFilter` and add `"mode": "keyword_fallback"` to the response, which is better UX).
  - `GET /api/v1/books/{id}/similar/`: nearest neighbours of that book's stored embedding. There's no API call at all, so it's cheap and a good first endpoint to build.
- **Learning extension, hybrid search:** combine Postgres full-text rank (`SearchVector`/`SearchRank`) with vector similarity (e.g. reciprocal rank fusion) so exact matches like an ISBN or a precise title still win.
- Cache query embeddings briefly (Django cache keyed by a hash of the query) to save API calls on repeated searches. Scoped throttle `semantic_search`: 30/min.
- Settings: `EMBEDDING_PROVIDER`, `EMBEDDING_MODEL`, `EMBEDDING_DIM`, `VOYAGE_API_KEY` in `.env` / `.env.example`.

✅ Done when: after `seed_data` + `reembed_books`, `GET /search/semantic/?q=dragons and political intrigue` returns fantasy books at the top, combined filters work, and `/books/{id}/similar/` returns sensible neighbours.

## Phase 9 — Claude recommendations
**Pattern: retrieve, then rerank.** Claude never invents books from its own knowledge. It only chooses from candidates out of *your* catalogue and explains why.

- `discovery/llm.py`: a thin wrapper around the `anthropic` SDK. It sets the model (`ANTHROPIC_MODEL`, a small fast model like Haiku is plenty for reranking), `max_tokens`, a short timeout and limited retries. It's the only place that imports `anthropic`, so tests mock one thing.
- `discovery/recommender.py`, step by step:
  1. **Taste profile:** the user's reviews with rating ≥4 → the average of those books' embeddings (optionally weighted by rating and recency). Also collect a few low-rated books as "disliked".
  2. **Candidates:** about 30 nearest books to the taste vector, excluding books already reviewed, the user's own books (if they're an author) and books that aren't `available`.
  3. **Cold start:** a user with no qualifying reviews gets `top-rated` books (with `"mode": "popular"`). Skip the Claude call entirely.
  4. **Rerank with Claude:** send the liked/disliked books (title, genres, rating, review snippet) and the candidates (id, title, author, genres, short description). Ask for structured output with a tool / JSON schema like `{"recommendations": [{"book_id": int, "reason": str}]}`, with up to 5 items and one-sentence reasons that refer to the user's liked books.
  5. **Validate:** parse the output with a DRF serializer. Drop any `book_id` that isn't in the candidate set (no hallucinated books) and remove duplicates. If fewer than 3 valid picks remain, fill up from the top vector candidates.
  6. **Fallback:** on timeout, API error or unparseable output, return the top vector candidates with a generic reason and `"mode": "similarity_fallback"`. The endpoint must never 500 because of Claude.
- **Endpoint:** `GET /api/v1/recommendations/` (`IsAuthenticated`). Response: `{"mode": "llm" | "similarity_fallback" | "popular", "results": [{book: BookListSerializer, reason}], "generated_at"}`.
- **Cost & performance:**
  - Cache the result per user (Django cache, Redis in prod) for e.g. 24 h. Invalidate it from the review signal when the user creates, edits or deletes a review.
  - Scoped throttle `recommendations`: e.g. 10/hour per user.
  - Log the model, token usage and latency of each call, so you can see what it costs.
  - Keep the prompt small: truncate descriptions and limit liked books to the 10 most recent.
- **Safety:** review text is user input. Put it inside clearly delimited sections of the prompt, tell the model to treat it as data, and rely on step 5's validation so a malicious review can't make the endpoint return arbitrary content or book ids.
- Settings: `ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL`, `RECOMMENDATIONS_CACHE_TTL`, `RECOMMENDATIONS_ENABLED` (a feature flag; when it's off, always use the similarity mode).

✅ Done when: a seeded "fantasy fan" gets fantasy picks with reasons that mention books they liked, a new user gets `popular`, and with the API key unset the endpoint still returns 200 in `similarity_fallback` mode.

## Phase 10 — Testing with pytest (do it alongside each phase, not only at the end)
- `pytest.ini`: `DJANGO_SETTINGS_MODULE=config.settings.test`, `addopts = --reuse-db -q --cov --cov-report=term-missing`. The test settings use a fast password hasher, `EMBEDDING_PROVIDER="fake"`, a local-memory cache and **no real API keys**. Tests run against Postgres with pgvector, never SQLite.
- `tests/factories.py`: factory_boy factories for `UserFactory` (with an `author` trait), `AuthorProfileFactory`, `GenreFactory`, `BookFactory` (with a valid generated ISBN-13, a description and a fake embedding) and `ReviewFactory`. They are test-only: factory-boy is a dev dependency, and app code (including `seed_data`) never imports them. Generated users are named `user{n}`/`author{n}` with `@example.com` emails, so they never clash with seeded users, and they have unusable passwords.
- `tests/conftest.py` fixtures: `api_client`, `user`, `author_user`, `admin_user`, `auth_client(user)` (use `force_authenticate` or a real JWT), `book`, `books_batch`, `fake_embeddings`, and `mock_claude` (patches `discovery.llm` to return a canned response; also has variants that raise a timeout or return invalid JSON).
- Test suites (use `@pytest.mark.parametrize` heavily):
  - **Validators/models:** ISBN checksum, future pub_date, price/rating constraints, `is_author`, `__str__`, `embedding_text()`.
  - **Serializers:** each custom `validate_*` and `validate()` rule.
  - **Auth:** register (success, duplicate email with different case, weak password, mismatched passwords), token obtain/refresh, blacklist → refresh returns 401, `/me`.
  - **Permissions matrix:** a parametrized table of role × endpoint × method → expected status (including `recommendations/` → 401 for anonymous).
  - **Books CRUD + actions:** `set-status`, `top-rated`, `reviews` GET/POST, duplicate review → 409/400, self-review → 400.
  - **Filtering/search/ordering/pagination:** each filter param, combined filters, invalid filter value → 400, `page_size` capped at 100, out-of-range page → 404 in the uniform format.
  - **Semantic search:** with hand-made vectors (e.g. book A = `[1,0,0…]`, book B = `[0,1,0…]`), the query closest to A ranks A first; filters combine with ranking; missing/too-short `q` → 400; books without an embedding are excluded; provider failure → 503 or keyword fallback; saving a book re-embeds only when the source text changed; `reembed_books` fills missing embeddings.
  - **Recommendations:** happy path with `mock_claude`; a hallucinated `book_id` is dropped and the list is filled up; already-reviewed and own books never appear; cold start → `popular` without calling Claude; timeout/invalid output → `similarity_fallback` with 200; the cache is hit on the second call and invalidated after a new review.
  - **Error format:** every error type returns the `{"error": {...}}` shape.
  - **Performance:** `django_assert_num_queries` on the book list and on semantic search, to prove there are no N+1 queries.
- Target: ≥90% coverage, enforced with `--cov-fail-under=90`.

## Phase 11 — Documentation
- drf-spectacular: `/api/schema/`, `/api/docs/` (Swagger UI) and `/api/redoc/`. Use `@extend_schema` on the custom actions, semantic search (document `q` and the filter params) and recommendations (document the `mode` values), and document the error schema.
- `README.md`: the project's purpose, how to run it (local and Docker), env vars (including the embedding/Anthropic settings and how to run without keys using the fake provider), an endpoint overview, example `curl` calls (register → token → create review → semantic search → recommendations), how to run `seed_data` + `reembed_books`, and how to run the tests.
- A short "How semantic search & recommendations work" section with a diagram: book text → embedding → pgvector; query → embedding → nearest neighbours; taste profile → candidates → Claude rerank → validation.

## Phase 12 — Production readiness
- **Settings split:**
  - `base`/`dev`/`prod`/`test`. django-silk moves into `dev`.
  - `prod` sets: `DEBUG=False`, `ALLOWED_HOSTS`/`CSRF_TRUSTED_ORIGINS` from env, `SECURE_SSL_REDIRECT`, HSTS, secure cookies, `SECURE_PROXY_SSL_HEADER`, JSON-only renderer (no browsable API), and Session auth removed.
- **PostgreSQL + pgvector** via `DATABASE_URL` (psycopg). The managed database must support the `vector` extension (check your host before choosing it). Run the test suite against the `pgvector/pgvector:pg16` image in CI too.
- **Redis** for the cache (recommendations, query embeddings) and throttling, via `django-redis` and `REDIS_URL`.
- **Static files:** whitenoise for the admin and docs assets; `collectstatic` in the Docker build.
- **Server:** gunicorn (`--workers 3`, with a `--timeout` longer than the Claude timeout), and a `/api/v1/health/` endpoint that checks the DB. Don't call the AI APIs from the health check.
- **Secrets:** `VOYAGE_API_KEY` and `ANTHROPIC_API_KEY` only come from env / the host's secret store, never from the image or the repo. Set a spending limit in both providers' consoles.
- **CORS:** `django-cors-headers` with an explicit list of allowed origins.
- **Logging:** structured console logging. The exception handler logs 5xx with a request id. Log AI call latency, token usage and fallbacks. Sentry is optional.
- **Docker:**
  - A multi-stage `Dockerfile` that runs as a non-root user. If you use sentence-transformers, download the model at build time and expect a much larger image; Voyage keeps the image small.
  - `docker-compose.yml` with `web`, `db` (`pgvector/pgvector:pg16`) and `redis` services, plus healthchecks.
  - An entrypoint that runs `migrate`.
- **Quality gates:** ruff (lint + format), a pre-commit hook, and `python manage.py check --deploy` with no warnings.
- **CI (GitHub Actions):** on push/PR, run ruff, then pytest with coverage against a `pgvector/pgvector:pg16` service, then the Docker build. CI uses the fake embedding provider and mocked Claude, so it needs no API keys. Optionally add a separate manual-trigger workflow with real keys from GitHub secrets for a smoke test.
- **Deploy:** Render, Railway or Fly.io with managed Postgres (with pgvector) and Redis. Set the env vars, run migrations on release, create a superuser, and run `seed_data --allow-prod` + `reembed_books` once to fill the demo catalogue (`seed_data --clear-only --allow-prod` removes it again). Smoke-test with the docs UI.

## Phase 13 — Stretch goals (optional, after production)
- Move re-embedding and recommendation pre-computation to Celery tasks (with Redis as the broker), and add an email confirmation on registration.
- Caching for `top-rated` (Redis).
- Natural-language query parsing: let Claude turn "fantasy under 15 euros from the last 5 years" into `BookFilter` params plus a semantic `q`, validated by the filter set.
- Embed review summaries, so search can match on what readers say about a book.
- Book cover `ImageField` with upload validation (size and type), stored in S3-compatible storage. Multimodal (image) embeddings for "covers like this one" are optional.
- Shopping: `Cart`, `Order`, `OrderItem` models and a stock quantity. Use `transaction.atomic` + `select_for_update` for checkout.
- An offline evaluation script for search quality: a small set of queries with expected books, measuring recall@10 when you change the embedding model or `embedding_text()`.
- Versioning (`URLPathVersioning`) with a v2 serializer change.

---

## Suggested order & milestones (one commit/PR per bullet)
1. Phase 0 → foundations fixed (git, deps, custom user, Postgres + pgvector, fresh migrations, admin)
2. Phase 10 setup (pytest, test settings, conftest) → start TDD from here on
3. Phase 1 + 2 → models refined (incl. `description`), serializers and validation, with tests
4. Phase 3 → viewsets, routes and actions, with tests
5. Phase 4 + 5 → auth and permissions, with the permission-matrix tests
6. Phase 6 → filter, search, order, paginate, with tests
7. Phase 7 → error format and throttling, with tests
8. Phase 8 → embeddings, `similar/`, then semantic search, with tests
9. Phase 9 → recommendations (cold start + similarity first, then the Claude rerank), with tests
10. Phase 11 + 12 → docs, Docker, CI, deploy
11. Phase 13 → stretch goals

## Verification (end-to-end)
- `pytest` is green with coverage ≥90%, and `ruff check .` is clean.
- `python manage.py check --deploy --settings=config.settings.prod` shows no warnings.
- `docker compose up` brings the API up on Postgres + pgvector and Redis, and `/api/docs/` loads.
- Manual flow in Swagger or curl:
  1. Register, then get a token.
  2. `GET /books/?genre=fantasy&price_max=20&search=ring&ordering=-avg_rating&page_size=5`
  3. POST a review → 201. POST it again → 409 in the uniform format.
  4. PATCH someone else's review → 403. Request with no token → 401.
  5. Admin `set-status` → 200. Logout (blacklist) → refreshing that token gives 401.
  6. `GET /search/semantic/?q=a slow-burn romance set in Victorian London&price_max=25` → relevant books first, each with a `score`.
  7. `GET /books/{id}/similar/` → books of a similar kind.
  8. As a seeded user with clear tastes, `GET /recommendations/` → `mode: "llm"` with reasons that mention their liked books. Call it again → served from the cache. Post a new review → the next call is regenerated.
  9. With `ANTHROPIC_API_KEY` removed, `GET /recommendations/` → still 200, `mode: "similarity_fallback"`.
- CI passes on GitHub (no API keys needed), and the deployed URL answers `/api/v1/health/`.