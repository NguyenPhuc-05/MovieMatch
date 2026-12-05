# Ảnh bìa MovieMatch

MovieMatch ghép mã phim MovieLens với mã TMDB trong `links.csv`. Web đọc `app/poster_paths.json` để hiện poster và dùng bìa MovieMatch khi chưa có poster hoặc ảnh bị lỗi. Trình duyệt tải ảnh danh sách khi người xem cuộn tới.

Đặt API Read Access Token của TMDB vào biến môi trường cục bộ `TMDB_READ_TOKEN`. Chạy lệnh sau từ thư mục repo, với `links.csv` của MovieLens Latest Small đã giải nén.

```powershell
python scripts/sync_posters.py
```

Dùng `--limit 100` để nhập thử 100 phim. Chạy lại cùng lệnh để tiếp tục sau khi dừng. Khi đã nhập xong, cập nhật `app/poster_paths.json` trong repo và khởi động lại web để áp dụng. Manifest chỉ chứa mã phim và đường dẫn ảnh. Giữ token trong môi trường cục bộ.
## Trailer

Chạy `python scripts/sync_trailers.py` với `TMDB_READ_TOKEN` và MovieLens `links.csv` để tạo `app/trailer_ids.json`. Script có thể chạy tiếp từ manifest nếu bị gián đoạn. Manifest chỉ lưu ID video YouTube hoặc giá trị rỗng. Script ưu tiên trailer chính thức trong kết quả TMDB và dùng ngày đăng để chọn khi có nhiều trailer cùng mức ưu tiên.

Phòng chiếu và trang chi tiết chỉ hiện nút đối với phim có ID hợp lệ. Người xem bấm nút mới tải trình phát. Có đường dẫn YouTube trực tiếp nếu video hạn chế nhúng.
