# Kịch bản demo 6–8 phút

1. **Mở đầu (30 giây):** giới thiệu bài toán quá tải lựa chọn phim, MovieLens Latest Small và hai link Web/Model API độc lập.
2. **Kiến trúc (60 giây):** chỉ sơ đồ README; nhấn mạnh offline training, Model API độc lập, Identity chung và một Postgres instance với database riêng.
3. **Khám phá (60 giây):** đăng nhập SSO, mở Khám phá, tìm “Matrix”, lọc Sci‑Fi, xem chi tiết và các phim tương tự.
4. **Dấu ấn cá nhân (90 giây):** chấm 4–5 sao cho hai phim khác nhau, thêm một phim vào watchlist, mở Dành cho bạn và giải thích gợi ý đa hạt giống.
5. **Persistence (45 giây):** mở Hồ sơ, refresh hoặc đăng xuất/đăng nhập lại để chứng minh rating/watchlist còn tồn tại.
6. **Quản trị (45 giây):** mở tab Quản trị bằng tài khoản owner, trình bày trạng thái Model API, số lượng phim/quan hệ, user và hoạt động.
7. **Mô hình (60 giây):** mở Swagger Model API, trình bày adjusted cosine + significance weighting và Precision@10 0.0662 so với baseline 0.1129 theo cùng tập chia.
8. **Kết thúc (30 giây):** mở trang Giới thiệu, nhắc lại khả năng tái triển khai qua Blueprint và pipeline.

## Phương án khi Free service cold start

Mở trước `/health` của Identity, Model API và Web khoảng 2–3 phút. Nếu Model API vẫn đang thức dậy, Web sẽ hiện cảnh báo thân thiện; chuyển sang phần kiến trúc rồi quay lại Khám phá sau.
