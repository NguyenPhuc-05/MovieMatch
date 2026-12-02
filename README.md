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
│   └── load_to_postgres.py         Nạp CSV vào PostgreSQL bằng lệnh COPY
├── data/                           Chứa dữ liệu raw/ready CSV (được .gitignore loại trừ)
├── tests/
│   ├── test_auth.py                Kiểm thử SSO, JWT audience, token hết hạn & bảo vệ API
│   └── test_health.py              Kiểm thử Swagger /docs & giao diện đăng nhập SSO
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

## Kiểm thử

```powershell
.\.venv\Scripts\python.exe -m pip install pytest httpx
.\.venv\Scripts\python.exe -m pytest -v
```

Bộ test kiểm tra `/docs`, trang đăng nhập SSO tại `/`, endpoint công khai `/api/config`, từ chối truy cập thiếu token (`401`), kiểm tra chữ ký JWT cục bộ, sai `audience` và token hết hạn.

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

1. **Tạo Blueprint trên Render:**
   - Vào **New + → Blueprint**, kết nối repository `NguyenPhuc-05/MovieMatch` (nhánh `main`).
   - `render.yaml` tự động khởi tạo Web Service `moviematch-api` (Free) và PostgreSQL `moviematch-db` (Free) kèm biến `CLIENT_ID=project-four-api`, `IDP_API_URL=https://identity-service-v2.onrender.com`, `VERIFY_TOKENS_WITH_IDENTITY=true`.
2. **Cấp quyền Client trên `identity-service-v2`:**
   - Trong Environment của service `identity-service-v2` trên Render, thêm `project-four-api` vào danh sách `CLIENT_IDS` (cách nhau bằng dấu phẩy).
3. **Nạp dữ liệu lên Render Postgres:**
   - Lấy **External Database URL** trong mục **Connections** của `moviematch-db`, sau đó chạy từ máy cá nhân:

```powershell
$env:DATABASE_URL="DAN_EXTERNAL_DATABASE_URL_VAO_DAY"
.\.venv\Scripts\python.exe scripts\load_to_postgres.py
```

> **Lưu ý gói Render Free:** Web Service Free tự ngủ sau 15 phút không có truy cập (lần mở lại đầu tiên mất ~1 phút; nên mở `/health` trước khi demo). Free Postgres có thời hạn 30 ngày; khi hết hạn chỉ cần tạo DB mới và chạy lại `scripts/load_to_postgres.py`.
