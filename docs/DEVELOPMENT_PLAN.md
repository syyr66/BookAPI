# BookAPI — Development Plan (from current state to production-ready)

## Context
A pet project to practise junior Django/DRF topics: ModelSerializer, custom validation, ModelViewSet, router, `@action`, registration, JWT auth, custom permissions, django-filter filtering, search, ordering, pagination, a uniform error format with correct status codes, and pytest testing. The domain is a book store API. Models exist in [books/models.py](../books/models.py): `AuthorProfile`, `User(AbstractUser)` (with an optional `author_profile` and an `is_author` property), `Book` (with ISBN and pub_date validators and a status enum) and `Review` (one per user per book). There is also a basic `BookViewSet` and a router.

**Problems in the current code that must be fixed first:**
1. `AUTH_USER_MODEL` is not set, so Django still uses `auth.User`. Your custom `User` is ignored, and `Review.reviewer` points to the wrong table.
2. The migrations don't match the models. `0001` creates `Author`, not `AuthorProfile`, and there is no `User` migration.
3. `rest_framework` is missing from `INSTALLED_APPS`. The venv also has a fake package, `django-rest-framework 0.1.0`. Remove it; the real one is `djangorestframework`.
4. `BookSerializer` repeats validators that ModelSerializer already copies from the model, so they run twice. It also uses `fields="__all__"`, and `updated_at` is writable.
5. There's no git repo, no requirements file, and the SECRET_KEY is written into settings. `ReviewSerializer` is a stub, and the tests are empty.

**End goal:** a versioned `/api/v1/` REST API with JWT auth, role-based permissions, a rich book catalogue (filter, search, sort, paginate), reviews with ratings, consistent JSON errors, ≥90% test coverage, OpenAPI docs, Docker, CI and a deployment.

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
│   ├── filters.py permissions.py admin.py
├── core/                       # shared code, no models
│   ├── exceptions.py           # custom exception handler + domain exceptions
│   ├── pagination.py
│   └── permissions.py          # generic permissions (IsAdminOrReadOnly, IsOwnerOrReadOnly)
├── tests/                      # pytest: conftest.py, factories.py, users/, books/, core/
├── requirements/ base.txt · dev.txt · prod.txt
├── Dockerfile · docker-compose.yml · .env.example · pytest.ini · pyproject.toml (ruff)
└── .github/workflows/ci.yml
```

### Roles
| Role | How it's determined | Can do |
|---|---|---|
| Anonymous | no token | read books, authors, genres, reviews; register; obtain a token |
| Reader | authenticated user | + create/edit/delete **own** reviews, view/edit own profile |
| Author | `user.is_author` (has `author_profile`) | + edit **own** books and own AuthorProfile; can't review own books |
| Admin/staff | `is_staff` | full CRUD on everything; change book status; link users to author profiles |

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
| `reviews/` · `reviews/{id}/` | GET, PATCH, DELETE | owner or admin may edit/delete |

---

## Phase 0 — Project hygiene & foundations
1. `git init`. Add a `.gitignore` covering venv, `__pycache__`, `db.sqlite3`, `.env`, `.coverage` and `htmlcov`. Commit the current state as the baseline.
2. In the venv, run `pip uninstall django-rest-framework` (the fake package), then install the real packages:
   `djangorestframework djangorestframework-simplejwt django-filter django-countries django-environ drf-spectacular`
   and the dev tools: `pytest pytest-django pytest-cov factory-boy ruff pre-commit`.
   Pin them in `requirements/{base,dev,prod}.txt`.
3. Settings:
   - Add `rest_framework`, `rest_framework_simplejwt.token_blacklist`, `django_filters` and `drf_spectacular` to `INSTALLED_APPS`.
   - Set `AUTH_USER_MODEL = "users.User"`.
   - Move SECRET_KEY, DEBUG, ALLOWED_HOSTS and DATABASE_URL into `.env` using django-environ, and commit a `.env.example`.
4. Create a `users` app and move `User` and `AuthorProfile` into it. Accounts are a separate concern from the catalogue, and this is the cheapest moment to do it, because we're resetting migrations anyway.
5. **Reset migrations.** Delete `db.sqlite3` and `books/migrations/000*.py`, then run `makemigrations users books` and `migrate`. A custom user model must be in the very first migration; that's why the reset is needed.
6. Register all models in the admin (`list_display`, `search_fields`, `list_filter`). Use `UserAdmin` for `User`. Create a superuser.
7. Use `/api/v1/` as the URL prefix and include `users.urls` and `books.urls` under it.

✅ Done when: `python manage.py check` is clean, the admin works, and `GET /api/v1/books/` returns `[]`.

## Phase 1 — Domain model refinement
- **Add a `Genre`** model (`name`, unique `slug`) and a `Book.genres` M2M field. This gives filtering practice on M2M and `SlugRelatedField` practice.
- **Review.rating:** consider `PositiveSmallIntegerField` with 1–5 validators instead of `Decimal(3,2)` (a simpler UX). Either works. Keep a DB `CheckConstraint` for the range alongside the existing `UniqueConstraint`.
- Add a DB `CheckConstraint(price >= 0)` on Book. Validators alone don't protect the DB.
- Add `Meta.ordering` to Review (`-created_at`). Add `db_index` on `Book.title`. Remove the unused `ValidationError` import.
- Write a `seed_data` management command (with factory_boy or Faker): ~20 authors, ~10 genres, ~200 books and reviews. You'll need it to see filtering and pagination working.

## Phase 2 — Serializers & custom validation (ModelSerializer)
`books/serializers.py`:
- `GenreSerializer` and `AuthorProfileSerializer`. The second shows `origin_country` as code + name and has a `books_count` from an annotation.
- `BookListSerializer`: a light version with `author` as a nested short form, `genres` as slugs, and `avg_rating`/`reviews_count` as read-only fields filled by queryset annotations.
- `BookDetailSerializer`: the full version with nested author and genres.
- `BookWriteSerializer`:
  - Fields: `author` (PK), `genres` (`SlugRelatedField(many=True)`).
  - List fields explicitly; `created_at`/`updated_at` are read-only.
  - **Drop the duplicate validators** (the model's validators are applied automatically). Keep only the custom `error_messages`.
- Custom validation exercises:
  - `validate_isbn` should normalize the value (strip hyphens and spaces), then validate the ISBN-13 **checksum**, not just its length.
  - `validate_title` strips whitespace and rejects empty strings.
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
- `SearchFilter`: `search_fields = ["title", "isbn", "author__name", "author__surname", "genres__name"]`. Try the `^`/`=` prefixes.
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
- Domain exceptions: `ConflictError(APIException)` with `status_code=409`, and `InvalidStatusTransition` (400 or 409).
- JSON `handler404`/`handler500` in `config/urls.py` so non-DRF URLs don't return HTML.
- Status-code checklist to verify:
  - 200 GET/PATCH, 201 POST, 204 DELETE
  - 400 validation, 401 no/invalid token, 403 not allowed, 404 missing, 405 wrong method
  - 409 conflict, 415 bad content type, 429 throttled
- Throttling: `AnonRateThrottle` 100/hour, `UserRateThrottle` 1000/hour, and a scoped `register`/`token` limit of 5/min.

## Phase 8 — Testing with pytest (do it alongside each phase, not only at the end)
- `pytest.ini`: `DJANGO_SETTINGS_MODULE=config.settings.test`, `addopts = --reuse-db -q --cov --cov-report=term-missing`. The test settings use a fast password hasher.
- `tests/factories.py`: factory_boy factories for `UserFactory`, `AuthorUserFactory`, `AuthorProfileFactory`, `GenreFactory`, `BookFactory` (with a valid generated ISBN-13) and `ReviewFactory`.
- `tests/conftest.py` fixtures: `api_client`, `user`, `author_user`, `admin_user`, `auth_client(user)` (use `force_authenticate` or a real JWT), `book`, `books_batch`.
- Test suites (use `@pytest.mark.parametrize` heavily):
  - **Validators/models:** ISBN checksum, future pub_date, price/rating constraints, `is_author`, `__str__`.
  - **Serializers:** each custom `validate_*` and `validate()` rule.
  - **Auth:** register (success, duplicate email with different case, weak password, mismatched passwords), token obtain/refresh, blacklist → refresh returns 401, `/me`.
  - **Permissions matrix:** a parametrized table of role × endpoint × method → expected status.
  - **Books CRUD + actions:** `set-status`, `top-rated`, `reviews` GET/POST, duplicate review → 409/400, self-review → 400.
  - **Filtering/search/ordering/pagination:** each filter param, combined filters, invalid filter value → 400, `page_size` capped at 100, out-of-range page → 404 in the uniform format.
  - **Error format:** every error type returns the `{"error": {...}}` shape.
  - **Performance:** `django_assert_num_queries` on the book list, to prove there are no N+1 queries.
- Target: ≥90% coverage, enforced with `--cov-fail-under=90`.

## Phase 9 — Documentation
- drf-spectacular: `/api/schema/`, `/api/docs/` (Swagger UI) and `/api/redoc/`. Use `@extend_schema` on the custom actions and document the error schema.
- `README.md`: the project's purpose, how to run it (local and Docker), env vars, an endpoint overview, example `curl` calls (register → token → create review), and how to run the tests.

## Phase 10 — Production readiness
- **Settings split:**
  - `base`/`dev`/`prod`/`test`.
  - `prod` sets: `DEBUG=False`, `ALLOWED_HOSTS`/`CSRF_TRUSTED_ORIGINS` from env, `SECURE_SSL_REDIRECT`, HSTS, secure cookies, `SECURE_PROXY_SSL_HEADER`, JSON-only renderer (no browsable API), and Session auth removed.
- **PostgreSQL** via `DATABASE_URL` (psycopg). Run the test suite against Postgres in CI too.
- **Static files:** whitenoise for the admin and docs assets; `collectstatic` in the Docker build.
- **Server:** gunicorn (`--workers 3`), and a `/api/v1/health/` endpoint that checks the DB.
- **CORS:** `django-cors-headers` with an explicit list of allowed origins.
- **Logging:** structured console logging. The exception handler logs 5xx with a request id. Sentry is optional.
- **Docker:**
  - A multi-stage `Dockerfile` that runs as a non-root user.
  - `docker-compose.yml` with `web` and `db` (postgres:16) services, plus a healthcheck.
  - An entrypoint that runs `migrate`.
- **Quality gates:** ruff (lint + format), a pre-commit hook, and `python manage.py check --deploy` with no warnings.
- **CI (GitHub Actions):** on push/PR, run ruff, then pytest with coverage against a Postgres service, then the Docker build.
- **Deploy:** Render, Railway or Fly.io with managed Postgres. Set the env vars, run migrations on release, and create a superuser. Smoke-test with the docs UI.

## Phase 11 — Stretch goals (optional, after production)
- Book cover `ImageField` with upload validation (size and type), stored in S3-compatible storage.
- Shopping: `Cart`, `Order`, `OrderItem` models and a stock quantity. Use `transaction.atomic` + `select_for_update` for checkout.
- Caching for `top-rated` (Redis), and an email confirmation on registration (Celery).
- Versioning (`URLPathVersioning`) with a v2 serializer change.

---

## Suggested order & milestones (one commit/PR per bullet)
1. Phase 0 → foundations fixed (git, deps, custom user, fresh migrations, admin)
2. Phase 8 setup (pytest + factories) → start TDD from here on
3. Phase 1 + 2 → models refined, serializers and validation, with tests
4. Phase 3 → viewsets, routes and actions, with tests
5. Phase 4 + 5 → auth and permissions, with the permission-matrix tests
6. Phase 6 → filter, search, order, paginate, with tests
7. Phase 7 → error format and throttling, with tests
8. Phase 9 + 10 → docs, Docker, CI, deploy
9. Phase 11 → stretch goals

## Verification (end-to-end)
- `pytest` is green with coverage ≥90%, and `ruff check .` is clean.
- `python manage.py check --deploy --settings=config.settings.prod` shows no warnings.
- `docker compose up` brings the API up on Postgres, and `/api/docs/` loads.
- Manual flow in Swagger or curl:
  1. Register, then get a token.
  2. `GET /books/?genre=fantasy&price_max=20&search=ring&ordering=-avg_rating&page_size=5`
  3. POST a review → 201. POST it again → 409 in the uniform format.
  4. PATCH someone else's review → 403. Request with no token → 401.
  5. Admin `set-status` → 200. Logout (blacklist) → refreshing that token gives 401.
- CI passes on GitHub, and the deployed URL answers `/api/v1/health/`.
