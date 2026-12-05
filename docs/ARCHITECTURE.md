# Kiến trúc và vận hành MovieMatch DA4

## Ranh giới module

1. `app/` là Web/BFF: xác thực SSO, render Jinja2, lưu dữ liệu người dùng và gọi Model API. Module này không truy vấn trực tiếp `movies` hay `movie_similarities`.
2. `model_service/` là API mô hình độc lập: giữ toàn bộ truy vấn catalog và thuật toán xếp hạng online. Các endpoint dữ liệu yêu cầu `X-API-Key`; `/health` và `/api/v1/model` public để demo/monitor.
3. `scripts/` là pipeline offline: tải/đọc MovieLens, tạo ma trận thưa, tính adjusted cosine, significance weighting, đánh giá và nạp PostgreSQL.
4. PostgreSQL là nguồn dữ liệu bền vững dùng chung. Bảng mô hình chỉ do pipeline ghi; bảng người dùng do Web ghi.

## Luồng xác thực

Web gửi username/password tới Identity qua server-side proxy. Identity cấp JWT có `aud=project-four-api`; Web đặt JWT vào cookie `HttpOnly`, `SameSite=Lax`, bật `Secure` ở production. Mỗi request được xác minh qua Identity `/me` và cache ngắn 30 giây. Web gọi Model API bằng khóa nội bộ riêng, không gửi JWT của người dùng sang service mô hình.

## Luồng gợi ý

- Tương tự một phim: Model API đọc tối đa 20 hàng đã xếp hạng từ `movie_similarities`.
- Cá nhân hóa: Web chọn tối đa 20 phim hạt giống từ rating ≥ 3 và watchlist, gán trọng số theo mức rating. Model API cộng điểm similarity có trọng số và loại các phim đã dùng làm hạt giống.
- Hồ sơ: Web lấy tối đa 50 phim bằng batch endpoint để tránh N+1 HTTP calls.

## Database

Logical database `moviematch` trên instance `skypulse-postgres`:

| Nhóm | Bảng | Chủ sở hữu ghi |
| --- | --- | --- |
| Mô hình | `movies`, `movie_similarities` | Offline loader |
| Runtime | `user_profiles`, `user_ratings`, `user_watchlist`, `user_activity` | Web app |

`AUTO_CREATE_RUNTIME_SCHEMA=true` chỉ tạo các bảng runtime, không thay đổi dữ liệu mô hình. `scripts/load_to_postgres.py` chịu trách nhiệm schema/data mô hình.

## Render

Blueprint `render.yaml` dùng `projects → environments → services` để gom DA4 vào một Project:

- `moviematch-api`: Web/BFF, build `requirements.txt`.
- `moviematch-model-api`: Model API, build `requirements-model.txt`.
- `moviematch-internal`: env group sinh `MODEL_API_KEY` dùng chung.

Blueprint lấy `MOVIEMATCH_POSTGRES_CLUSTER_URL` từ instance Postgres hiện có. Hai service kết nối tới database `moviematch` trên instance đó. Web dùng `MODEL_API_URL` để gọi endpoint công khai của Model API. Cả hai chạy ở Singapore với gói Free, một Uvicorn worker và health path `/health`.

## Khôi phục

DA3 kết nối database `skypulse_pm25`. DA4 Web và Model API chọn database `moviematch` trên cùng instance Render `skypulse-postgres`. Dữ liệu DA4 không dùng bảng của DA3. Hai database vẫn dùng chung tài nguyên máy chủ, lịch hết hạn và thông tin kết nối cấp instance. Để tách hạ tầng hoàn toàn, cấp instance riêng cho DA4, chuyển dữ liệu `moviematch` và đổi kết nối của cả hai service DA4 sau khi kiểm tra bản sao.

1. Tạo database mới hoặc logical database `moviematch`.
2. Đặt `DATABASE_URL` trỏ trực tiếp tới database `moviematch` khi chạy `scripts/load_to_postgres.py` để nạp catalog và bảng tương đồng.
3. Cho Web khởi động với `AUTO_CREATE_RUNTIME_SCHEMA=true`.
4. Nếu có backup runtime, restore bốn bảng người dùng.
5. Với Web và Model API, kiểm tra `MOVIEMATCH_POSTGRES_CLUSTER_URL` trước. Cả hai ứng dụng ưu tiên biến này hơn `DATABASE_URL` và tự chọn database `moviematch` trong cụm. `render.yaml` hiện lấy biến này từ `skypulse-postgres`. Nếu chuyển cụm, cập nhật nguồn cấu hình của cả hai dịch vụ. `DATABASE_URL` chỉ được dùng khi biến cụm chưa đặt.
6. Kiểm tra `/health` của Identity, Model API và Web, rồi kiểm tra `/ready` của Web.
