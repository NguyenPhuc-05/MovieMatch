# Checklist nghiệm thu DA4

## Theo hợp đồng đặt hàng

- [x] MovieLens Latest Small; pipeline tái lập được.
- [x] Item–Item CF với Adjusted Cosine và Significance Weighting.
- [x] So sánh Precision@10/HitRate@10 với popularity baseline.
- [x] Model API độc lập, FastAPI, OpenAPI/Swagger và health check.
- [x] Web người dùng độc lập, responsive, đỏ–đen, có tìm kiếm và gợi ý tương tự.
- [x] Tính năng cá nhân: Dành cho bạn, rating, watchlist, hồ sơ sở thích.
- [x] Tab Quản trị, Hồ sơ, Giới thiệu và điều hướng rõ ràng.
- [x] Identity SSO dùng chung, audience riêng `project-four-api`.
- [x] PostgreSQL lưu lâu dài; schema runtime tách schema mô hình.
- [x] Render Blueprint gom hai service vào Project và không cấp Postgres dư thừa.
- [x] Test tự động cho Web, auth, persistence và Model API.

## Trước khi demo production

- [ ] Blueprint plan đã được review và approve.
- [ ] Model API và Web đều ở trạng thái Live.
- [ ] Kết nối của hai service cùng trỏ logical database `moviematch`.
- [ ] Web gọi đúng hostname của service mô hình.
- [ ] Identity `CLIENT_IDS` có `project-four-api` và vẫn giữ DA1–DA3.
- [ ] Đăng ký/đăng nhập thật thành công.
- [ ] Chấm điểm + thêm watchlist, refresh và đăng nhập lại vẫn còn dữ liệu.
- [ ] `/for-you` sinh danh sách sau ít nhất hai phim hạt giống.
- [ ] Tài khoản owner mở được `/admin`; user thường bị từ chối.
- [ ] Mở `/health` của ba service trước buổi demo. Web cần trả `ready` ở `/ready` để xác nhận gọi được catalog có xác thực.

## Tiêu chí lỗi chấp nhận

- Không rò API key hoặc connection string trong repo/log/UI.
- Model API lỗi phải hiển thị thông báo thân thiện; Web vẫn render được.
- Redirect sau POST chỉ cho phép đường dẫn nội bộ.
- Search giới hạn query/limit; batch tối đa 50 id; personalized giới hạn seed và kết quả.
