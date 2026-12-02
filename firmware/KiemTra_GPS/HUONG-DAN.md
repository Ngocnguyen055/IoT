# Kiểm tra riêng GPS NEO-6M

Bản test giữ nguyên UART2, RX=GPIO18, TX=GPIO19, 9600 baud như firmware chính. Không gửi lệnh cấu hình, đổi baud hoặc reset GPS. Không cần thư viện mới ngoài TinyGPSPlus đã dùng trong dự án.

## Chạy thử

1. Giữ nguyên dây nối và nguồn như đang chạy. Không tháo ăng-ten hoặc đổi nguồn điện theo suy đoán. Có thể giữ web và Cloudflare đang mở.
2. Trong Arduino IDE, mở `KiemTra_GPS.ino` trong thư mục này, chọn ESP32 Dev Module và đúng cổng COM rồi Upload.
3. Mở Serial Monitor ở **115200 baud**. Kiểm tra dòng `[FIRMWARE] GPS-only diagnostic 2026-12-01`.
4. Đợi khoảng 20 giây, sao chép một đoạn có các dòng `[NMEA]`, đặc biệt `$GPGGA`, `$GPRMC`, `$GPGSV` (hoặc tiền tố `GN`), và hai dòng `[GPS-TEST]`/`[HEX]` liên tiếp. Chưa cần chờ thêm 10 phút chỉ để kiểm tra giao tiếp.

**Trong lúc chạy sketch này, ESP32 không đo nhịp tim/pin, không nhận SOS và không gửi dữ liệu lên web.** Web có thể hiện dữ liệu cũ rồi báo ngoại tuyến. Sketch không điều khiển 4G; nếu module 4G vẫn được cấp nguồn thì bản test chưa loại trừ hoàn toàn nhiễu do module đó.

## Đọc kết quả

- `uptime_s` tăng đều: ESP32 đang chạy liên tục; nếu quay về số nhỏ thì đối chiếu việc khởi động/nạp/reset.
- `chars` và `delta`: số ký tự tổng cộng và số mới nhận trong khoảng báo vừa qua. Khi `delta=0`, xem thêm nhiều khoảng liên tiếp để xác định dữ liệu ngừng hay chỉ gián đoạn.
- `nmea_ok` tăng: đã nhận các câu có checksum hợp lệ; chưa chứng minh đã có câu GGA/RMC hoặc có tọa độ.
- `sats_valid=0`: TinyGPSPlus chưa giải mã được trường số vệ tinh; `sats=0` lúc này là giá trị thay thế, không phải kết luận không có vệ tinh trong tầm nhìn.
- `[NMEA]` là dữ liệu module phát ra. GGA cho biết trạng thái fix và số vệ tinh dùng; GSV mô tả số vệ tinh trong tầm nhìn và thông tin tín hiệu. Cần đọc nội dung thực tế trước khi kết luận.
- `[HEX]` hiển thị tối đa 32 byte đầu nhận được trong mỗi khoảng báo, giúp nhận diện dữ liệu nhị phân hoặc bản tin không hoàn chỉnh. `NO_NEW_BYTES` nghĩa khoảng đó không nhận được byte nào.
- `fix=YES` và `[POSITION]` có tọa độ: bộ giải mã đã nhận tọa độ hợp lệ được cập nhật trong vòng 10 giây. Cần thử lại firmware chính và đối chiếu bản tin gửi lên web.

Log không gửi tới dịch vụ nào, nhưng có thể chứa vị trí thực của thiết bị nếu GPS đã có fix.

Tham khảo: [u-blox 6 — mô tả NMEA GGA/GSV](https://content.u-blox.com/sites/default/files/products/documents/u-blox6_ReceiverDescrProtSpec_%28GPS.G6-SW-10018%29_Public.pdf), [TinyGPSPlus](https://github.com/mikalhart/TinyGPSPlus).

## Kết quả kiểm tra phần mềm ngày 01/12/2026

- Kiểm tra trên máy dùng đúng thư viện TinyGPSPlus đã cài và vòng đọc của sketch: giải mã bản tin mẫu GP/GN, trạng thái chưa fix, checksum sai, dòng quá dài và tọa độ cũ đều đạt.
- Kiểm tra vòng lặp nội bộ UART trên ESP32 thật: UART1 và UART2 đều gửi/nhận đủ 67 byte và giải mã đúng bản tin mẫu. Phép thử này không kiểm tra dây ngoài hoặc module GPS.
- Thử nhận thụ động ở GPIO18/19 và GPIO22/23, các tốc độ 9600, 4800, 38400, 57600, 115200 trong 120 giây: không có bản tin NMEA hợp lệ. Đây không phải kiểm tra mọi cấu hình đầu ra có thể có của module.
- Sau phép thử đã khôi phục và đối chiếu đúng bản test GPS ban đầu trên ESP32. Log và kết quả chi tiết nằm trong `.runtime/gps-checks/uart-probe/`, được Git bỏ qua.
- Cần đo nguồn ngay tại bo GPS và sau ổn áp, kiểm tra GND và thông mạch TX GPS tới GPIO18, rồi đối chiếu cấu hình đầu ra/chế độ nguồn của module. Chưa đủ bằng chứng kết luận module GPS hỏng.

## Khôi phục hoạt động SOS và web

Mở lại `../ESP32_Firmware/ESP32_Firmware.ino` rồi Upload. Nếu vẫn giữ cửa sổ Cloudflare cũ thì không cần tạo link mới. Nếu tunnel đã đổi địa chỉ, chạy `Ket-noi-thiet-bi.cmd` để chuẩn bị cấu hình mới trước khi nạp firmware chính.
