# Firmware chính SOS / MAX30102 / 4G

## Bản sửa ngày 17/11/2026

- Ghép URL sau khi bỏ khoảng trắng đầu/cuối và dấu / dư. Bản đã nạp trước đó chứa dấu cách sau tên miền, làm địa chỉ thành ...trycloudflare.com /api/device/telemetry.
- Chờ hết dòng phản hồi HTTPACTION trước khi đọc mã trạng thái. Dữ liệu UART có thể đến thành nhiều phần.
- Tiếp tục đọc MAX30102, GPS, nút SOS và INA219 khi chờ phản hồi AT/HTTPS. Không để thao tác mạng ngắt cửa sổ lấy mẫu nhịp tim.
- Dùng getFIFORed/getFIFOIR để lấy các mẫu theo đúng thứ tự trong bộ đệm. Khi phát hiện mất mẫu, thu lại cửa sổ mới trước khi tính.
- Giữ bản chụp dữ liệu ngay khi xếp cảnh báo vào hàng đợi. Việc bỏ ngón tay sau đó không xóa số đo của cảnh báo đã xếp.
- In trạng thái RED, IR, BPM/SpO2 và cờ valid, điện áp pin, hàng đợi mỗi 5 giây để kiểm tra.

## Nạp đúng bản đã sửa

1. Giữ Chay-web.cmd và Ket-noi-thiet-bi.cmd đang chạy. Không cần mở lại tunnel chỉ để nạp bản sửa này.
2. Đóng cửa sổ Arduino đang giữ bản code cũ, rồi mở lại file ESP32_Firmware.ino tại thư mục này từ ổ đĩa. File modem_protocol.h và device_config.local.h phải ở cùng thư mục.
3. Chọn ESP32 Dev Module và cổng USB của ESP32, bấm Upload.
4. Mở Serial Monitor ở 115200 baud. Bản mới phải có dòng:

       [FIRMWARE] SOS telemetry fix 2026-11-17

   Và dòng [SERVER] phải có tên miền Cloudflare đang dùng, không có khoảng trắng trước đường dẫn API.
5. Đặt ngón tay ổn định lên cảm biến 20-30 giây. Quan sát các dòng [STATE], đặc biệt RED, IR, BPM(valid=...), SpO2(valid=...).
6. Bấm SOS một lần. Kiểm tra [SOS], [EVENT], [HTTPS] POST ... => 200, [UPLOAD] OK rồi đối chiếu sự kiện mới trên web.

Để kiểm tra bản mới, dùng dấu nhận dạng [FIRMWARE] trong Serial Monitor. Nếu chưa có dòng này, nội dung code cũ vẫn đang chạy trên ESP32.

## Chẩn đoán GPS khi chưa có tọa độ

Firmware in thêm `[GPS-CONFIG] RX=18 TX=19 baud=9600` khi khởi động và một dòng `[GPS]` mỗi khoảng 5 giây. Việc thêm log không đổi chân nối, tốc độ GPS hay dữ liệu gửi lên web.

- `chars`: tổng số ký tự ESP32 đã nhận từ GPS; `delta`: số ký tự mới kể từ lần báo trước.
- `nmea_ok`: tổng số câu NMEA có checksum đúng; `nmea_bad`: tổng số câu có checksum sai.
- `fix=YES`: đã giải mã được tọa độ hợp lệ và cập nhật trong vòng 10 giây; `GPS=` là tọa độ sẽ dùng trong gói dữ liệu tại thời điểm kiểm tra.
- `sats`: số vệ tinh sử dụng theo câu GGA đã giải mã; giá trị này có thể cũ nếu dữ liệu GPS ngừng đến.

Đối chiếu ít nhất hai dòng liên tiếp:

- `chars=0`, `delta=0`: ESP32 chưa nhận được ký tự GPS. Cần kiểm tra nguồn, GND, dây TX của GPS tới GPIO18, cấu hình chân và cổng UART; chưa thể kết luận module hỏng.
- `chars` tăng nhưng `nmea_ok` không tăng: có ký tự nhưng chưa giải mã được câu NMEA hợp lệ. Cần kiểm tra baud, định dạng đầu ra và chất lượng đường truyền.
- `nmea_ok` tăng nhưng `fix=NO`: đường giao tiếp đang có câu NMEA hợp lệ; cần đối chiếu thêm nội dung GGA/RMC, khả năng thu vệ tinh, ăng-ten và nguồn. Chưa đủ để khẳng định phần mềm hoàn toàn đúng hoặc module hỏng.
- `fix=YES` và có tọa độ nhưng web vẫn chưa hiện: kiểm tra gói `[UPLOAD]`, phản hồi `[HTTPS]` và thời gian dữ liệu cuối trên web.

Sau khi mở lại sketch và nạp, giữ Serial Monitor ở 115200 baud rồi gửi hai dòng `[GPS]` cách nhau khoảng 5 giây. Không cần mở lại Cloudflare chỉ để nạp phần chẩn đoán này.

Nếu cần xem dữ liệu GPS gốc và kiểm tra riêng giao tiếp mà không chạy các tác vụ cảm biến/HTTPS, dùng [bản test GPS riêng](../KiemTra_GPS/HUONG-DAN.md). Bản test tạm thay firmware chính trên ESP32; cần nạp lại firmware chính sau khi kiểm tra để khôi phục SOS và gửi dữ liệu web.

## Phần trăm pin

Web hiển thị đúng battery_pct mà thiết bị gửi. Công thức đang là bảng ước tính cho pin LiPo 1S: điện áp từ 3,0 V trở xuống được quy về 0%; 4,2 V trở lên được quy về 100%. Ví dụ 2,988 V được tính thành 0%, không phải lỗi tải giao diện.

Đây là ước tính dựa trên điện áp, không phải mạch đo dung lượng pin chuyên dụng. Cần đối chiếu điện áp thật tại pin bằng đồng hồ với battery_voltage từ INA219. Nếu hai giá trị khác nhau, cần kiểm tra điểm đo IN+/IN-, GND, dây và sụt áp trên đường nguồn trước khi hiệu chỉnh bảng.

## Kiểm tra phần mềm đã chạy

Từ thư mục dự án:

    .venv\Scripts\python.exe tests\check_firmware.py

Bộ kiểm tra dùng trực tiếp các hàm xử lý phản hồi/hàng đợi từ firmware: URL có khoảng trắng, phản hồi UART chia nhỏ, timeout vẫn phục vụ cảm biến, giữ số đo cảnh báo và bảng pin. Sau đó biên dịch sketch bằng bộ công cụ ESP32 đã cài. Đây là kiểm tra phần mềm; vẫn cần nạp và kiểm tra với phần cứng thực.

Hàng đợi cảnh báo hiện nằm trong RAM, giữ qua lần modem thử kết nối lại nhưng không giữ qua lần mất nguồn/reset ESP32.

## Cấu hình riêng từ giai đoạn 1

`DEVICE_ID`, `DEVICE_KEY` và `SERVER_BASE` nằm trong `device_config.local.h`, được `Ket-noi-thiet-bi.cmd` tạo/cập nhật và Git bỏ qua. `device_config.example.h` là mẫu để đọc, không phải cấu hình được nạp. Trên checkout mới, chạy web và script kết nối để có header thật trước khi biên dịch.

Việc tách header giữ nguyên giá trị cấu hình trên máy tại thời điểm cải tổ. Thuật toán cảm biến và giao thức gửi dữ liệu không thay đổi ở giai đoạn này.

Tham khảo thuật toán: [SparkFun Example8_SPO2](https://github.com/sparkfun/SparkFun_MAX3010x_Sensor_Library/blob/master/examples/Example8_SPO2/Example8_SPO2.ino).

## Edge AI kiểm tra chất lượng tín hiệu PPG

PPGNet là mô hình hai lớp đã được huấn luyện để phân loại dạng sóng PPG. ESP32 xử lý trực tiếp kênh IR của MAX30102, lấy mẫu lại về cửa sổ 512 điểm ở 64 Hz, lọc Butterworth 0,5–8 Hz và chuẩn hóa trước khi suy luận. Cửa sổ đầu tiên cần khoảng 8 giây dữ liệu liên tục, sau đó suy luận mỗi 4 giây. Tác vụ suy luận riêng nhận cửa sổ qua hàng đợi FreeRTOS. Khi ngón tay rời cảm biến hoặc lấy mẫu bị gián đoạn, thiết bị thu một cửa sổ mới.

Model trả `clean` hoặc `noisy`. Dashboard hiển thị nhãn từ lần gửi telemetry gần nhất. Khi chưa đủ mẫu, suy luận lỗi hoặc kết quả quá cũ, thiết bị bỏ trường này khỏi bản tin. Kết quả `noisy` ngắt quá trình tích lũy cảnh báo thường. Mức khẩn dùng hai lần tính hợp lệ liên tiếp để xác nhận.

### Chuẩn bị mô hình một lần

1. Lưu [ZIP PPGNet của tác giả](https://github.com/onwusikasomkenechukwu/ppg-sqi-cnn/archive/54d8eaaa13bffe5af34cdea74ae8112794985dd5.zip) tại `.runtime/ppg-edge/ppg-sqi-cnn-main.zip`, rồi chạy từ thư mục gốc dự án.

   ```powershell
   .\.venv\Scripts\python.exe scripts/prepare_ppgnet.py .runtime/ppg-edge/ppg-sqi-cnn-main.zip
   ```

2. Script tạo `ppgnet_model.local.h` cạnh sketch bằng thư viện chuẩn của Python. Script đọc trọng số gốc, gộp BatchNorm vào lớp tích chập và xuất các mảng float32. Sketch dùng C++ để chạy các lớp PPGNet ở chế độ suy luận. File trọng số đóng gói được lưu riêng trên máy. Khi chưa có header, sketch in `[PPG-AI] Checkpoint not embedded`. [Kiến trúc PPGNet](https://github.com/onwusikasomkenechukwu/ppg-sqi-cnn/blob/54d8eaaa13bffe5af34cdea74ae8112794985dd5/model.py)
3. Với **MongoDB Atlas**, dừng web và chạy `Khoi-tao-MongoDB.cmd` trước khi nạp firmware mới. Bước này nhận diện validator cũ, bổ sung trường tùy chọn và tạo chỉ mục lịch sử có loại sự kiện nhịp tim thấp. **SQLite** tự tạo cột và chỉ mục cần thiết khi web khởi động. Sau đó chạy web, chuẩn bị tunnel nếu cần và Upload theo hướng dẫn firmware ở trên.

### Đối chiếu khi nạp

- Mở Serial Monitor 115200 baud. Log `[PPG-AI] PPGNet ready, checkpoint=20788910afae` xác nhận tác vụ AI đã khởi động với checkpoint đã đóng gói. Sau khi giữ ngón tay ổn định đủ cửa sổ, log `[PPG-AI] state=... inference_ms=...` cho biết nhãn và thời gian xử lý trên thiết bị.
- Thử giữ tay yên và cử động nhẹ trong nhiều lượt để đo tỷ lệ đánh dấu nhầm. Mô hình nguồn học trên tín hiệu cổ tay. Nhãn trên dữ liệu đầu ngón tay của MAX30102 vẫn cần đối chiếu trong các lượt đo thực tế.
- Thử khi modem chưa có mạng. Log Serial vẫn phải có kết quả mới. Khi có lại 4G, thấy dòng **Chất lượng tín hiệu PPG (Edge AI)** trên Trang chủ đổi theo bản tin mới.

## Hai mức cảnh báo sinh hiệu

Ngưỡng dành cho nguyên mẫu IoT khi người trưởng thành đang nghỉ. MAX30102 trong mạch thử dùng để minh họa cách hệ thống xử lý dữ liệu và cảnh báo. Chất lượng phép đo quang có thể bị ảnh hưởng bởi chuyển động và điều kiện đo. [Nhịp tim khi nghỉ theo American Heart Association](https://www.heart.org/en/health-topics/high-blood-pressure/The-facts-about-high-blood-pressure/all-about-heart-rate-pulse) · [Giới hạn phép đo SpO₂ theo FDA](https://www.fda.gov/consumers/consumer-updates/pulse-oximeter-basics)

| Chỉ số | Cảnh báo thường | Cảnh báo khẩn |
| --- | --- | --- |
| Nhịp tim thấp | 40–59 BPM | Dưới 40 BPM |
| Nhịp tim cao | 101–120 BPM | Trên 120 BPM |
| SpO₂ thấp | 93–94% | 92% trở xuống |

- **Cảnh báo thường** được tạo khi các kết quả tính hợp lệ của cùng chỉ số ở mức thường liên tục ít nhất 12 giây. Mất tiếp xúc, gián đoạn lấy mẫu, kết quả không hợp lệ hoặc PPGNet báo nhiễu đều ngắt thời gian tích lũy. Khi AI chưa có nhãn, firmware dùng ngưỡng tiếp xúc IR và cờ hợp lệ của thuật toán MAX30102.
- **Cảnh báo khẩn** được xếp gửi khi có hai kết quả tính hợp lệ liên tiếp cùng ở mức khẩn. Hai lần tính cách nhau khoảng một giây trong điều kiện lấy mẫu bình thường. PPGNet chưa được kiểm chứng trên đầu ngón tay của mạch nên nhãn AI chỉ ngắt cảnh báo thường. Một đợt đã sinh cảnh báo thường có thể nâng lên mức khẩn.
- **Truyền sự kiện** ưu tiên SOS bấm tay, rồi mức khẩn và các sự kiện còn lại. Cảnh báo được chụp cùng BPM, SpO₂ và GPS nếu có fix lúc phát sinh. Bản tin gửi kèm số giây từ lúc xếp hàng tới lúc bắt đầu gửi. Backend dùng số đó để ước tính thời điểm phát sinh trên web, đồng thời giữ giờ nhận để theo dõi kết nối. Thời gian đến web phụ thuộc modem và mạng 4G.

Chạy `tests/check_firmware.py` để đối chiếu các giá trị sát ranh giới và thử thời gian bằng dữ liệu giả lập trong kiểm thử. Thử nghiệm phần cứng cần đánh giá riêng trên các lượt đo ổn định.
