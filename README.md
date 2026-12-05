# MovieMatch DA4 — hệ thống gợi ý phim cá nhân hóa

MovieMatch triển khai mô hình **Item–Item Collaborative Filtering** trên MovieLens Latest Small thành một sản phẩm hoàn chỉnh: web người dùng, Model API độc lập, Identity SSO dùng chung DA1–DA4 và PostgreSQL lưu hồ sơ, đánh giá, watchlist lâu dài.

## Điểm nhấn cá nhân

- Giao diện đỏ–đen kiểu rạp phim, responsive; tab Khám phá, Dành cho bạn, Hồ sơ, Quản trị và Giới thiệu tách rõ ràng.
- Gợi ý đa hạt giống: kết hợp phim người dùng chấm điểm cao và watchlist thay vì chỉ xem một phim tương tự.
- Hồ sơ sở thích, lịch sử đánh giá, watchlist và nhật ký hoạt động được lưu trong PostgreSQL.
- Trang quản trị hiển thị sức khỏe Model API, số liệu catalog, người dùng và tương tác.
- Web không chứa logic mô hình. Hai service giao tiếp qua API key nội bộ và có Swagger/health check riêng.
- Runtime trên Render không cài pandas/scipy/sklearn; mô hình được huấn luyện offline rồi nạp kết quả vào PostgreSQL.

## Kiến trúc

```text
Người dùng
   │ cookie SSO
   ▼
MovieMatch Web ───────► Identity SSO dùng chung (aud=project-four-api)
   │ HTTPS + X-API-Key
   ▼
MovieMatch Model API
   │
   └──────────────► PostgreSQL logical database `moviematch`
                     ├─ movies, movie_similarities
                     └─ user_profiles, user_ratings,
                        user_watchlist, user_activity

Offline pipeline: MovieLens → adjusted cosine → significance weighting → CSV → PostgreSQL
```

| Thành phần | Entry point | Vai trò |
| --- | --- | --- |
| Web người dùng | `app.main:app` | UI, SSO, dữ liệu cá nhân, proxy API |
| Model API | `model_service.main:app` | Search, popular, similar, personalized, stats |
| Pipeline | `scripts/build_recommendations.py` | Huấn luyện offline trên ma trận thưa |
| Nạp dữ liệu | `scripts/load_to_postgres.py` | Tạo schema và COPY dữ liệu mô hình |

## Mô hình và kết quả

Adjusted Cosine trừ trung bình rating từng người dùng trước khi tính cosine. Significance weighting giảm độ tin cậy của cặp phim có ít người đánh giá chung:

`similarity_final = similarity × min(common_raters / 10, 1)`

| Metric @10 | MovieMatch | Popularity baseline |
| --- | ---: | ---: |
| Precision | 0.0662 | 0.1129 |
| Hit rate | 0.4387 | 0.5414 |

Đánh giá dùng chính sách xếp hạng của Model API, chọn hạt giống theo timestamp trong tập train, loại tất cả phim đã chấm trong train và giữ phim test có rating từ 4 sao làm đáp án. Mô hình không bù phim phổ biến khi danh sách ngắn. MovieLens không có watchlist, nên phép đo chỉ dùng rating. Trong phép đo này, baseline phổ biến đạt điểm cao hơn mô hình cá nhân hóa.

Dữ liệu sẵn có: 9.742 phim, 45.324 quan hệ tương tự; tham số chính `MIN_RATINGS_PER_MOVIE=10`, `MIN_COMMON_RATERS=3`, `FINAL_K=20`.

## Chạy cục bộ

Yêu cầu Python 3.12 và PostgreSQL có logical database `moviematch`.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-train.txt
.\.venv\Scripts\python.exe -m pip install pytest
Copy-Item .env.example .env
$env:DATABASE_URL="postgresql+psycopg://postgres:postgres@localhost:5432/moviematch"
.\.venv\Scripts\python.exe scripts\build_recommendations.py
.\.venv\Scripts\python.exe scripts\load_to_postgres.py
```

Trước khi chạy pipeline, giải nén [MovieLens Latest Small](https://grouplens.org/datasets/movielens/latest/) vào `data/ml-latest-small/`. Chỉnh `DATABASE_URL` trong `.env` nếu cấu hình cục bộ khác mặc định.

Chạy hai service ở hai terminal.

```powershell
# Terminal 1 — Model API
$env:MODEL_API_KEY="local-dev-key"
.\.venv\Scripts\python.exe -m uvicorn model_service.main:app --env-file .env --reload --port 8001

# Terminal 2 — Web
$env:MODEL_API_URL="http://127.0.0.1:8001"
$env:MODEL_API_KEY="local-dev-key"
$env:AUTO_CREATE_RUNTIME_SCHEMA="true"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --env-file .env --reload --port 8000
```

- Web: `http://127.0.0.1:8000`
- Web API docs: `http://127.0.0.1:8000/docs`
- Model API docs: `http://127.0.0.1:8001/docs`

## API chính

| Service | Endpoint | Mô tả |
| --- | --- | --- |
| Web | `GET /discover` | Tìm kiếm và duyệt theo thể loại |
| Web | `GET /for-you` | Gợi ý đa hạt giống cá nhân hóa |
| Web | `GET /profile`, `/admin`, `/about` | Hồ sơ, quản trị, giới thiệu |
| Web | `GET /api/movies`, `/api/movies/{id}/similar` | API cho client người dùng |
| Model | `GET /api/v1/movies/search` | Tìm kiếm catalog |
| Model | `GET /api/v1/movies/batch` | Lấy tối đa 50 phim trong một request |
| Model | `GET /api/v1/movies/{id}/similar` | Top phim tương tự |
| Model | `POST /api/v1/recommendations/personalized` | Xếp hạng đa hạt giống |
| Model | `GET /api/v1/model`, `/api/v1/stats` | Metadata và thống kê mô hình |

## Kiểm thử

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m compileall -q app model_service scripts tests
```

Bộ test bao phủ SSO/JWT, cookie, health/docs, tìm kiếm, batch, tương tự, cá nhân hóa, persistence và quyền truy cập quản trị. Checklist nghiệm thu và kịch bản demo nằm trong [`docs/ACCEPTANCE.md`](docs/ACCEPTANCE.md) và [`docs/DEMO_SCRIPT.md`](docs/DEMO_SCRIPT.md).

## Render và PostgreSQL

Không tạo Postgres Free thứ hai. DA4 dùng **cùng instance `skypulse-postgres` nhưng logical database riêng `moviematch`**; dữ liệu DA3 và DA4 tách bằng database name. Đây là phương án tiết kiệm slot và vẫn cô lập dữ liệu ở mức database.

`render.yaml` khai báo hai Free Web Services trong môi trường `Production` của project `da4-moviematch`, lấy mã từ nhánh `da4-v2`. Blueprint tham chiếu kết nối nội bộ của `skypulse-postgres` và env group sinh `MODEL_API_KEY`. Web kết nối Model API bằng `MODEL_API_URL`. Ứng dụng chọn riêng logical database `moviematch` từ thông tin kết nối. Database phải có dữ liệu MovieLens trước khi Model API vượt qua health check. Trên `identity-service-v2`, kiểm tra `CLIENT_IDS` gồm `project-four-api` cùng các client DA1–DA3.

- [Web MovieMatch](https://moviematch-api-r0so.onrender.com)
- [Swagger của Model API](https://moviematch-model-api.onrender.com/docs)
- [Project DA4 trên Render](https://dashboard.render.com/project/prj-dc84o5k9v7es73840v20)

Xem chi tiết vận hành tại [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

> Render Free Web Service có thể ngủ khi không hoạt động. Trước buổi demo, mở `/health` của Identity, Model API và Web, sau đó kiểm tra `/ready` trên Web. Dashboard ghi `skypulse-postgres` hết hạn ngày 01/01/2027. Cần sao lưu dữ liệu người dùng và chuyển PostgreSQL trước mốc đó để giữ dữ liệu của cả DA3 và DA4. [Giới hạn Render Free](https://render.com/docs/free#free-postgres)
