# MovieMatch — Hệ thống gợi ý phim Collaborative Filtering

**MovieMatch** là ứng dụng web gợi ý phim xây dựng trên bộ dữ liệu **MovieLens Latest Small** (~100,000 lượt đánh giá trên ~9,700 phim từ ~610 người dùng). Hệ thống sử dụng **Item–Item Collaborative Filtering** với **Adjusted Cosine**, **ma trận thưa** và **Significance Weighting**, được thiết kế theo kiến trúc tách **Offline Pipeline** khỏi **Runtime Web Service** để vận hành mượt mà trên gói **Render Free** (0.1 CPU, 512 MB RAM).

Hệ thống tích hợp **Identity SSO** dùng chung với DA1, DA2 và DA3 (`identity-service-v2`), cấp phát và xác thực JWT cho `aud=project-four-api`.

---

## Điểm nổi bật về kiến trúc

- **Tách Offline Training & Online Serving:** Toàn bộ bước xử lý dữ liệu lớn (`pandas`, `scipy.sparse`, `scikit-learn`) chạy ngoại tuyến trên máy cá nhân để xuất CSV. Web Service trên Render chỉ cài `requirements.txt` gọn nhẹ, không cài thư viện ML, giúp build nhanh và tiết kiệm RAM.
- **Thuật toán ổn định & có độ tin cậy:** Dùng **Adjusted Cosine** (trừ trung bình rating của từng user để loại bỏ thiên lệch chấm điểm dễ/khắt khe), lọc nhiễu theo số lượt đánh giá tối thiểu và áp dụng **Significance Weighting** để tránh cặp phim ít người đánh giá chung bị thổi phồng điểm tương đồng.
- **Truy vấn PostgreSQL tối ưu:** Chỉ sử dụng 2 bảng (`movies`, `movie_similarities`) với index `idx_movies_lower_title` và `idx_similarity_movie_rank` trên `(movie_id, rank)`, nạp nhanh bằng PostgreSQL `COPY`. Mỗi truy vấn gợi ý đọc tối đa 20 dòng mà không cần tính toán lại.
- **Tối ưu tài nguyên Render Free:** Chạy `uvicorn` với **1 worker** và SQLAlchemy connection pool nhỏ (`pool_size=2`, `max_overflow=1`, `pool_pre_ping=True`).
- **Identity SSO dùng chung (DA1/DA2/DA3):**
  - API (`/api/*`) bảo vệ bằng `HTTPBearer` (`Authorization: Bearer <token>`).
  - Giao diện web Jinja2 hỗ trợ đăng nhập/đăng ký SSO qua server-side proxy (`/auth/login`, `/auth/register`) lưu `HttpOnly` cookie, tránh lỗi CORS khi triển khai trên domain mới.
  - Production bật `VERIFY_TOKENS_WITH_IDENTITY=true` (kiểm tra `aud=project-four-api` và xác minh token qua `/me` kèm cache TTL 30s); không sao chép khóa ký `JWT_SECRET` sang service này.

---

## Thuật toán & Thông số mặc định

1. **Adjusted Cosine:** Chuẩn hóa rating của người dùng $u$ cho phim $i$ theo trung bình của chính người dùng đó: $r'_{u,i} = r_{u,i} - \bar{r}_u$, sau đó tính cosine similarity trên ma trận thưa `csr_matrix` bằng `NearestNeighbors(metric="cosine", algorithm="brute")`.
2. **Significance Weighting:** Giảm trọng số với các cặp phim có ít người cùng đánh giá ($n_{ij}$):

$$s_{\text{final}}(i, j) = s(i, j) \cdot \min\left(\frac{n_{ij}}{N}, 1\right)$$

| Thông số | Giá trị | Ý nghĩa |
| --- | --- | --- |
| `MIN_RATINGS_PER_MOVIE` | `10` | Bỏ phim quá thưa lượt đánh giá |
| `MIN_COMMON_RATERS` | `3` | Số người đánh giá chung tối thiểu |
| `SIGNIFICANCE_THRESHOLD` ($N$) | `10` | Ngưỡng đạt trọng số đầy đủ `1.0` |
| `CANDIDATE_K` | `60` | Số láng giềng ứng viên lấy từ `NearestNeighbors` |
| `FINAL_K` | `20` | Số phim gợi ý tối đa lưu cho mỗi phim |

---

## Cấu trúc dự án

```text
moviematch/
├── app/
│   ├── __init__.py
│   ├── auth.py                     Xác thực JWT / Identity SSO & cookie session
│   ├── database.py                 SQLAlchemy engine, session pool & URL normalizer
│   ├── main.py                     FastAPI routes (HTML Jinja2, Auth proxy & REST API)
│   ├── models.py                   ORM models (movies, movie_similarities)
│   ├── queries.py                  SQL queries tối ưu dùng index
│   ├── templates/                  Giao diện HTML Jinja2 (base, index, recommendations)
│   └── static/style.css            CSS responsive
├── scripts/
│   ├── schema.sql                  DDL tạo bảng, ràng buộc CHECK và index PostgreSQL
│   ├── build_recommendations.py    Pipeline offline: lọc, tính Adjusted Cosine & xuất CSV
│   ├── evaluate_model.py           Đánh giá offline Precision@10 & kiểm tra định tính
│   └── load_to_postgres.py         Nạp CSV vào PostgreSQL bằng lệnh COPY
├── data/                           Chứa dữ liệu raw/ready CSV (được .gitignore loại trừ)
├── tests/
│   ├── test_auth.py                Kiểm thử SSO, JWT, /me 503/timeout & auth_error
│   ├── test_health.py              Kiểm thử Swagger /docs & giao diện đăng nhập SSO
│   └── test_movies.py              Kiểm thử tìm kiếm nhiều từ khóa, gợi ý & lỗi 404
├── requirements.txt                Dependencies runtime tối giản cho Render
├── requirements-train.txt          Dependencies cho pipeline offline (pandas, scipy, sklearn)
├── render.yaml                     Render Blueprint (Web Service Free + PostgreSQL Free)
├── .python-version                 Phiên bản Python (3.12.8)
└── .env.example                    Mẫu biến môi trường
```

---

## Chạy cục bộ (Local Development)

Yêu cầu **Python 3.12** và **PostgreSQL** (local hoặc Render Postgres).

### 1. Khởi tạo môi trường & cài đặt thư viện

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements-train.txt
Copy-Item .env.example .env
```

### 2. Tải dữ liệu MovieLens & chạy pipeline offline

Tải `ml-latest-small.zip` từ [GroupLens MovieLens Latest](https://grouplens.org/datasets/movielens/latest/) và giải nén vào `data/ml-latest-small/` (đảm bảo có `movies.csv` và `ratings.csv`), sau đó chạy:

```powershell
.\.venv\Scripts\python.exe scripts\build_recommendations.py
```

Kết quả sinh ra `data/movies_ready.csv` (**9,742** phim) và `data/similarities_ready.csv` (**45,324** quan hệ gợi ý).

### 3. Nạp dữ liệu vào PostgreSQL & khởi chạy ứng dụng

```powershell
$env:DATABASE_URL="postgresql+psycopg://postgres:postgres@localhost:5432/moviematch"
.\.venv\Scripts\python.exe scripts\load_to_postgres.py
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

Truy cập:
- Giao diện web: `http://127.0.0.1:8000/`
- Swagger UI: `http://127.0.0.1:8000/docs`
- Health check: `http://127.0.0.1:8000/health`

---

## Đánh giá mô hình (Offline Evaluation)

Chạy đánh giá trên bộ `ml-latest-small` (chia 80% train / 20% test theo từng người dùng có ≥ 10 lượt đánh giá, ngưỡng liên quan `rating >= 4.0`):

```powershell
.\.venv\Scripts\python.exe scripts\evaluate_model.py
```

- **Tập dữ liệu đánh giá:** `80,672` train ratings, `20,164` test ratings, **604** người dùng được đánh giá.
- **Item–Item CF (Adjusted Cosine + Significance Weighting):** `Precision@10 = 0.1334` (`HitRate@10 = 0.6126`)
- **Baseline phim phổ biến (Popularity):** `Precision@10 = 0.1129` (`HitRate@10 = 0.5414`)
- Kiểm tra định tính Top 10 gợi ý cho 10 phim phổ biến (như *Forrest Gump*, *Shawshank Redemption*, *Pulp Fiction*, *The Matrix*, *Star Wars IV*, *Terminator 2*) cho kết quả nhất quán về thể loại và loạt phim (ví dụ *Star Wars IV* gợi ý *Star Wars V* với `sim=0.6790`, *Star Wars VI* với `sim=0.6257`; *Terminator 2* gợi ý *The Terminator* với `sim=0.5020`).

---

## Kiểm thử

```powershell
.\.venv\Scripts\python.exe -m pip install pytest httpx
.\.venv\Scripts\python.exe -m pytest -v
```

Bộ test (**16/16 passed** trên Python 3.12) kiểm tra `/docs`, trang đăng nhập SSO tại `/`, `/api/config`, từ chối truy cập thiếu token (`401`), kiểm tra chữ ký JWT sai/hết hạn/sai `audience`, xác thực `/me` (kể cả lỗi non-JSON và timeout trả `503`), không hiển thị nguyên văn `auth_error` từ URL, tìm kiếm nhiều từ khóa (`"The Matrix"` -> `"Matrix, The (1999)"`), gợi ý phim và lỗi `404`.

---

## Endpoints chính

| Nhóm | Endpoint | Mô tả | Yêu cầu xác thực |
| --- | --- | --- | --- |
| **System** | `GET /health` | Kiểm tra trạng thái app & kết nối PostgreSQL | Public |
| **System** | `GET /docs` | Tài liệu Swagger OpenAPI tự động | Public |
| **Auth** | `GET /api/config` | Trả về `idp_api_url` và `client_id` | Public |
| **Auth** | `POST /auth/login`, `/auth/register`, `/auth/logout` | Đăng nhập / đăng ký SSO qua `HttpOnly` cookie | Public |
| **Auth** | `GET /api/profile` | Thông tin người dùng hiện tại từ SSO | Bearer / Cookie |
| **Web UI** | `GET /`, `GET /recommendations/{movie_id}` | Tìm phim & xem top 20 phim tương tự | Cookie SSO |
| **REST API** | `GET /api/movies?q=...&limit=10` | Tìm kiếm phim theo một phần tiêu đề | Bearer / Cookie |
| **REST API** | `GET /api/movies/{movie_id}/similar?limit=20` | Lấy danh sách tối đa 20 phim tương tự | Bearer / Cookie |

---

## Triển khai lên Render & kết nối Identity SSO

- **Web Service (Production):** [https://moviematch-api-r0so.onrender.com](https://moviematch-api-r0so.onrender.com) ([Render Dashboard](https://dashboard.render.com/web/srv-dc8c99t9el5s73fpes9g))
- **Project DA4:** [https://dashboard.render.com/project/prj-dc84o5k9v7es73840v20](https://dashboard.render.com/project/prj-dc84o5k9v7es73840v20)
- **PostgreSQL (dùng chung instance `skypulse-postgres`, database riêng `moviematch`):** [https://dashboard.render.com/d/dpg-dc7tto7lk1mc73frube0-a](https://dashboard.render.com/d/dpg-dc7tto7lk1mc73frube0-a)

1. **Cấu hình Web Service `moviematch-api` trên Render:**
   - Kết nối repo `NguyenPhuc-05/MovieMatch` (nhánh `main`, auto-deploy).
   - Đặt `DATABASE_URL` = **Internal Database URL** trỏ tới database `moviematch`.
   - Đặt `Health Check Path` = `/health` và đưa service vào project `da4`.
   - Các biến môi trường SSO: `CLIENT_ID=project-four-api`, `IDP_API_URL=https://identity-service-v2.onrender.com`, `VERIFY_TOKENS_WITH_IDENTITY=true`, `IDENTITY_VERIFICATION_CACHE_SECONDS=30`.
2. **Cấp quyền Client trên `identity-service-v2`:**
   - Trong Environment của service `identity-service-v2` trên Render, nối thêm `project-four-api` vào danh sách `CLIENT_IDS` (cách nhau bằng dấu phẩy, giữ nguyên các giá trị cũ).
3. **Nạp dữ liệu lên database `moviematch`:**
   - Thêm IP tạm thời vào Allowlist của `skypulse-postgres`, tạo database `moviematch`, chạy `scripts/load_to_postgres.py` trỏ tới database `moviematch`, sau đó xóa IP khỏi Allowlist.

> **Lưu ý gói Render Free:** Web Service Free tự ngủ sau 15 phút không có truy cập (lần mở lại đầu tiên mất ~1 phút; nên mở `/health` trước khi demo). Free Postgres có thời hạn 30 ngày; khi hết hạn chỉ cần tạo DB mới và chạy lại `scripts/load_to_postgres.py`.
