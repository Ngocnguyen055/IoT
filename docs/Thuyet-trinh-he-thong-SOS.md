# Hệ thống cảnh báo SOS và theo dõi vị trí qua 4G

Tài liệu thuyết trình của Nhóm 12. Các slide 5–9 giới thiệu phần cứng và sơ đồ nối chân. Các slide 10–13 trình bày firmware, web và kết quả thử. [Slide Hệ thống SOS](../Slide/He-thong-SOS.pptx)

## 1. Bài toán và kiến trúc

Người dùng có thể bấm một nút trên thiết bị để gửi yêu cầu trợ giúp. Trong lúc hoạt động bình thường, ESP32 tự gửi nhịp tim, SpO₂, vị trí GPS và thông số nguồn thử nghiệm khi có dữ liệu. Người theo dõi đăng nhập web để xem số đo, lịch sử sự kiện và vị trí tương ứng. Họ cũng có thể yêu cầu thiết bị gửi một bản tin định vị từ xa.

```mermaid
flowchart LR
    Sensors["MAX30102 và INA219"] -->|I2C| ESP["ESP32 DevKit"]
    GPS["GPS NEO-6M"] -->|NMEA qua UART2| ESP
    Button["Nút SOS"] -->|GPIO21| ESP
    ESP <-->|Lệnh AT qua UART1| LTE["SIMCom A7670C"]
    LTE <-->|HTTPS qua 4G LTE| CF["Cloudflare Quick Tunnel"]
    CF <-->|cloudflared chuyển đến localhost| Flask["Flask trên máy tính"]
    Flask <-->|PyMongo| DB[("MongoDB Atlas")]
    Web["Trình duyệt quản trị"] <-->|HTTP API và cookie phiên| Flask
```

ESP32 thu thập dữ liệu và quyết định khi nào tạo sự kiện. Modem A7670C thực hiện kết nối mạng và gửi yêu cầu HTTPS. Cloudflare cung cấp địa chỉ HTTPS công khai, còn tiến trình `cloudflared` chuyển yêu cầu về Flask tại `http://127.0.0.1:5000`. Flask xác thực, kiểm tra và lưu dữ liệu. Trình duyệt đọc API Flask để hiển thị. [Firmware chính](../firmware/ESP32_Firmware/ESP32_Firmware.ino) · [Script kết nối](../connect_device.py) · [Điểm khởi chạy web](../run_local.py)

## 2. Phần cứng theo slide

| Phần cứng | Vai trò trong nguyên mẫu | Kết nối với ESP32 |
| --- | --- | --- |
| **ESP32 DevKit** | Điều phối cảm biến, đọc nút SOS, tạo JSON và điều khiển modem. | Dùng hai bộ điều khiển I²C, hai UART phần cứng và GPIO21. |
| **SIMCom A7670C và SIM dữ liệu** | Đăng ký mạng 4G LTE, chạy phiên TLS và gửi/nhận HTTP theo lệnh ESP32. | UART1, 115200 baud, 8N1. ESP32 RX GPIO16 nhận từ TXD modem, ESP32 TX GPIO17 nối tới RXD modem. |
| **MAX30102** | Đọc tín hiệu quang đỏ và hồng ngoại từ ngón tay. ESP32 dùng các mẫu để tính nhịp tim và SpO₂. | I²C bus 0, địa chỉ 7 bit `0x57`, SDA GPIO23 và SCL GPIO22, 100 kHz. |
| **GPS NEO-6M và anten GPS** | Thu tín hiệu vệ tinh và xuất các câu NMEA. Anten hỗ trợ thu GPS. | UART2, 9600 baud, 8N1. ESP32 RX GPIO18 nhận từ TX GPS, ESP32 TX GPIO19 là chiều ngược lại. |
| **INA219** | Đo điện áp bus, sụt áp shunt và dòng ở khối nguồn thử. | I²C bus 1, địa chỉ 7 bit `0x40`, SDA GPIO27 và SCL GPIO26, 100 kHz. |
| **Nút SOS** | Tạo sự kiện khi người dùng nhấn. | GPIO21 bật `INPUT_PULLUP`. Nhả nút đọc HIGH, nhấn nút kéo chân về GND và đọc LOW. |
| **Pin 3,7 V một cell và TP4056** | Khối pin và sạc dùng để thử giám sát nguồn. | ESP32 đọc khối nguồn qua INA219. Theo slide, nguyên mẫu dùng nguồn USB từ máy tính khi trình diễn. |
| **Breadboard** | Giữ các kết nối của mạch thử để dễ đo và thay dây. | Các linh kiện được lắp thành nguyên mẫu trên breadboard. |

Các số GPIO trong bảng là số chân **phía ESP32**. Với UART, TX ở một đầu đi vào RX ở đầu kia. `8N1` là 8 bit dữ liệu, không có bit chẵn lẻ, một bit dừng. Serial Monitor USB dùng 115200 baud để xem log. [Slide 5–9](../Slide/He-thong-SOS.pptx) · [Khởi tạo cổng và cảm biến trong firmware](../firmware/ESP32_Firmware/ESP32_Firmware.ino)

## 3. Giao thức và định dạng dữ liệu

| Đường giao tiếp | Giao thức hoặc cơ chế | Vai trò cụ thể |
| --- | --- | --- |
| ESP32 ↔ MAX30102 và INA219 | **I²C** | SDA truyền dữ liệu và SCL truyền xung nhịp. ESP32 khởi tạo giao dịch, chọn cảm biến bằng địa chỉ và đọc dữ liệu từ thanh ghi hoặc bộ đệm. Mỗi cảm biến có một bus riêng theo cách đấu của nguyên mẫu. |
| NEO-6M → ESP32 | **UART và NMEA** | UART chở byte nối tiếp. NMEA quy định cấu trúc câu GPS dạng văn bản. `TinyGPSPlus` giải mã từng ký tự để cập nhật tọa độ, tuổi dữ liệu, số vệ tinh và thống kê checksum. |
| ESP32 ↔ A7670C | **UART và lệnh AT** | ESP32 gửi lệnh văn bản. Modem trả kết quả lệnh và có thể gửi thông báo đến sau, như kết quả của một yêu cầu HTTP. |
| Nút SOS → ESP32 | **Tín hiệu số trên GPIO** | Firmware đọc mức chân trong vòng lặp, phát hiện lần chuyển sang LOW và kiểm tra khoảng cách thời gian giữa hai lần nhấn được chấp nhận. |
| A7670C ↔ Internet | **4G LTE** | SIM và modem cung cấp đường truy cập Internet. Firmware kiểm tra SIM, trạng thái đăng ký mạng và ngữ cảnh dữ liệu đang hoạt động. |
| A7670C ↔ địa chỉ công khai Cloudflare | **HTTPS, HTTP API, JSON** | HTTPS bảo vệ kết nối bằng TLS. `POST` mang JSON số đo, `GET` hỏi lệnh. Cả hai dùng header `X-Device-Key`. |
| Cloudflare ↔ Flask | **Cloudflare Tunnel, chuyển tiếp HTTP nội bộ** | `cloudflared` nối địa chỉ công khai với Flask tại cổng 5000 trên máy chạy web. |
| Flask ↔ MongoDB Atlas | **Giao thức MongoDB qua PyMongo** | Backend lưu và truy vấn dữ liệu, quản lý bộ đếm ID và trạng thái lệnh. |
| Trình duyệt ↔ Flask | **HTTP API, JSON, cookie phiên** | JavaScript gọi API cùng origin với trang. Trình duyệt gửi cookie phiên quản trị và chủ động hỏi dữ liệu theo chu kỳ. |

Trong một lần gửi SOS, **UART** mang byte lệnh giữa ESP32 và modem, **AT** chỉ modem thực hiện yêu cầu, **4G LTE** cung cấp đường truyền Internet, **HTTPS** vận chuyển yêu cầu qua kết nối TLS và **JSON** mô tả các trường của bản tin. [Firmware và xử lý phản hồi modem](../firmware/ESP32_Firmware/modem_protocol.h) · [Hợp đồng API](api-contract.md)

### Khởi tạo 4G và phiên HTTPS

1. ESP32 thử `AT` để kiểm tra modem, dùng `AT+CPIN?` để kiểm tra SIM, `AT+CEREG?` để kiểm tra đăng ký mạng LTE, rồi dùng `AT+CGATT?` và `AT+CGACT?` để kiểm tra đường dữ liệu. Sketch sử dụng ngữ cảnh dữ liệu CID 1 đã hoạt động trên modem.
2. Firmware đọc giờ modem bằng `AT+CCLK?` và thử đồng bộ **NTP** nếu giờ chưa đạt kiểm tra sơ bộ. Modem dùng thời gian này khi kiểm tra chứng chỉ TLS. Backend gán thời gian lưu bản tin bằng đồng hồ của máy chạy Flask.
3. Firmware kiểm tra tệp CA `gts_r4.pem` đã có trên modem, cấu hình xác thực chứng chỉ máy chủ và bật SNI để kết nối theo tên miền. Sau đó firmware mở phiên HTTP, gắn cấu hình TLS, URL và header khóa thiết bị.
4. Với `POST`, ESP32 khai báo số byte bằng `AT+HTTPDATA`, đợi modem báo `DOWNLOAD`, truyền JSON rồi yêu cầu gửi bằng `AT+HTTPACTION=1`. Với `GET`, firmware dùng `AT+HTTPACTION=0` và đọc thân phản hồi bằng `AT+HTTPREAD`.
5. Modem có thể trả `OK` trước, rồi mới trả dòng `+HTTPACTION` chứa phương thức, mã HTTP và độ dài phản hồi. Firmware đợi dòng hoàn chỉnh vì một phản hồi có thể về thành nhiều phần qua UART. Nó chấp nhận mã HTTP 2xx, còn API ghi thành công hiện trả 200.

Script `Ket-noi-thiet-bi.cmd` tạo `device_config.local.h` chứa `DEVICE_ID`, `DEVICE_KEY` và `SERVER_BASE` để biên dịch firmware. Khi Quick Tunnel cấp URL khác, chạy lại bước chuẩn bị cấu hình và nạp firmware đã cập nhật URL. [Firmware chính](../firmware/ESP32_Firmware/ESP32_Firmware.ino) · [Xử lý phản hồi AT và URL](../firmware/ESP32_Firmware/modem_protocol.h) · [Hướng dẫn chạy web](../Huong-dan-chay-web.md)

## 4. Luồng thu thập và gửi dữ liệu

### 4.1. Bản tin định kỳ

1. Sau khi cấp nguồn, ESP32 khởi tạo các cổng nối tiếp, hai bus I²C và nút SOS. Vòng lặp đọc GPS, nút, MAX30102 và INA219. Firmware vẫn gọi hàm phục vụ các phần này trong lúc đợi modem trả lời.
2. GPS được đọc theo luồng byte. Firmware dành mốc khoảng **10 ms** để gọi đọc MAX30102, khoảng **3 giây** cho INA219 và khoảng **5 giây** để in log trạng thái. Các mốc này được kiểm tra trong vòng lặp bằng `millis()`.
3. Khi modem sẵn sàng, firmware tạo `event: "telemetry"` theo chu kỳ danh nghĩa **15 giây**. Gói mang các giá trị mới nhất đã có tại thời điểm tạo JSON. Thiết bị tự bắt đầu gửi khi có kết nối. Thời gian thực tế có thể dài hơn do modem, mạng và các sự kiện đang chờ. Sau lần thử gửi một sự kiện trong hàng đợi, firmware tính lại mốc gửi định kỳ.
4. Thiết bị `POST /api/device/telemetry`. Nếu Flask lưu thành công, ESP32 nhận HTTP 200 và in `[UPLOAD] OK`. Trình duyệt hiển thị bản tin khi đọc API dashboard ở lượt kế tiếp.

### 4.2. Cách firmware tạo từng số đo

- **Nhịp tim và SpO₂.** ESP32 đọc lần lượt mẫu RED/IR trong bộ đệm FIFO của MAX30102. Tín hiệu IR dưới `50000` làm xóa cửa sổ đo đang thu. ESP32 tính khi có đủ **100 mẫu** và tính lại sau mỗi **25 mẫu mới** bằng `maxim_heart_rate_and_oxygen_saturation`. Nếu phát hiện khoảng trống lấy mẫu hoặc FIFO dồn quá mức, firmware bỏ cửa sổ tính cũ. BPM và SpO₂ được kiểm tra hợp lệ riêng. Chỉ số chưa đạt điều kiện được gửi là `null`.
- **Vị trí GPS.** Firmware chỉ gửi `lat` và `lon` khi TinyGPSPlus có tọa độ hợp lệ với tuổi dữ liệu **dưới 10 giây**. Chưa có fix hoặc tọa độ đã cũ thì cả hai trường là `null`. `gps_satellites` là số vệ tinh mà bộ giải mã đã nhận, mặc định 0 khi chưa có giá trị hợp lệ. Luồng NMEA, số vệ tinh và tọa độ mới là ba thông tin cần đối chiếu riêng.
- **Nguồn thử nghiệm.** INA219 trả điện áp bus, sụt áp qua shunt và dòng điện. Firmware tính điện áp phía pin bằng **điện áp bus + điện áp shunt tính theo volt**. Sau đó firmware nội suy `battery_pct` theo bảng pin 1 cell, với 3,00 V quy về 0% và 4,20 V quy về 100%. Phần trăm là ước tính theo điện áp và có thể dao động theo tải hoặc khi sạc. Bản hiện tại hiển thị số đo nguồn, chưa tạo sự kiện pin yếu tự động.

[Firmware chính](../firmware/ESP32_Firmware/ESP32_Firmware.ino) · [Ghi chú về cảm biến, GPS và pin](../firmware/ESP32_Firmware/README.md)

### 4.3. SOS và cảnh báo tự động

| Sự kiện trong JSON | Điều kiện tạo |
| --- | --- |
| `telemetry` | Đến lượt gửi số đo định kỳ. |
| `button` | Nút vừa chuyển sang LOW và đã qua hơn 250 ms kể từ lần nhấn được chấp nhận gần nhất. Giữ nút chỉ tạo một sự kiện cho lần nhấn đó. |
| `high_bpm` | BPM hợp lệ và **lớn hơn 100** trong **3 kết quả tính liên tiếp**. |
| `low_spo2` | SpO₂ hợp lệ và **nhỏ hơn 90%** trong **3 kết quả tính liên tiếp**. |
| `remote` | ESP32 đọc được lệnh `LOCATE` và xếp bản tin phản hồi. |

Hai cảnh báo sinh lý có bộ đếm riêng. Một kết quả bình thường hoặc không hợp lệ đưa bộ đếm tương ứng về 0. Firmware chỉ tạo một cảnh báo cho một đợt vượt ngưỡng liên tục và áp dụng khoảng chờ tối thiểu **120 giây** giữa hai lần báo cùng loại. Đây là các ngưỡng thử nghiệm của nguyên mẫu. [Điều kiện tạo sự kiện trong firmware](../firmware/ESP32_Firmware/ESP32_Firmware.ino)

Khi xếp sự kiện, ESP32 **chụp JSON ngay lúc đó**. Nếu người dùng rút tay trong lúc chờ gửi, số đo đã chụp của sự kiện vẫn còn. Hàng đợi chứa tối đa **8** sự kiện trong RAM và gửi theo thứ tự xếp. Mỗi lần bấm hợp lệ có thể tạo một mục `button` riêng. Với các loại sự kiện khác, nếu đã có một mục cùng loại đang chờ thì firmware bỏ qua lần xếp trùng.

Khi đủ điều kiện thử gửi, sự kiện đứng đầu hàng đợi được xử lý trước bản tin định kỳ và lượt hỏi lệnh. Các lần bắt đầu thử gửi sự kiện cách nhau khoảng 15 giây trở lên theo lịch firmware. Nếu POST lỗi, bản tin sự kiện còn trong RAM để thử lại. Nếu nhận 2xx, ESP32 bỏ mục đầu hàng đợi. Hàng đợi có thể đầy khi mất kết nối kéo dài và sẽ mất khi ESP32 mất nguồn hoặc khởi động lại. Bản tin định kỳ được tạo theo từng lượt gửi.

### 4.4. Bản tin minh họa

Ví dụ cho `POST /api/device/telemetry` với `Content-Type: application/json`. Đây là dữ liệu minh họa một lần bấm nút khi đã có số đo sinh lý và chưa có tọa độ GPS.

```json
{
  "device_id": "ngoc-01",
  "event": "button",
  "lat": null,
  "lon": null,
  "gps_satellites": 0,
  "bpm": 82,
  "spo2": 98,
  "battery_pct": 57.0,
  "battery_voltage": 3.86,
  "current_ma": 0.8
}
```

`device_id` nhận diện thiết bị, `event` nêu lý do gửi, `lat` và `lon` là vĩ độ và kinh độ tính bằng độ. `bpm` là số nhịp mỗi phút, `spo2` và `battery_pct` tính theo phần trăm, `battery_voltage` tính bằng V, `current_ma` tính bằng mA. `null` biểu thị chưa có số đo hợp lệ, còn 0 là một giá trị được giữ nguyên. Flask bổ sung `ts` theo thời điểm nhận, đơn vị Unix giây. Vì vậy, khi SOS phải chờ mạng, thời gian trên web có thể muộn hơn lúc bấm nút. [Hợp đồng API](api-contract.md) · [Mô hình bản tin](../backend/app/models/reading.py)

## 5. Luồng lệnh định vị từ web

```mermaid
sequenceDiagram
    participant W as Trình duyệt
    participant F as Flask
    participant D as MongoDB Atlas
    participant E as ESP32 qua modem và Tunnel
    W->>F: POST /api/command với LOCATE
    F->>D: Ghi lệnh LOCATE cho device_id
    F-->>W: Đã xếp lệnh, chờ thiết bị kết nối
    E->>F: GET /api/device/command?device_id=...
    F->>D: Đọc trạng thái lệnh
    F-->>E: LOCATE (text/plain)
    E->>E: Xếp bản tin remote với dữ liệu vừa chụp
    E->>F: POST /api/device/telemetry với event remote
    F->>D: Lưu bản tin và đặt lệnh về NONE trong một giao dịch
    F-->>E: HTTP 200
    W->>F: GET /api/dashboard
    F-->>W: Trả sự kiện remote và trạng thái lệnh
```

- Khi người dùng bấm **Yêu cầu định vị**, web gửi `{"device_id":"ngoc-01","command":"LOCATE"}`. Flask ghi trạng thái chờ cho thiết bị. Việc bấm lại khi lệnh đang chờ cập nhật cùng một bản ghi lệnh.
- ESP32 chủ động hỏi Flask khoảng **20 giây/lần** theo lịch danh nghĩa. Nếu không có lệnh chờ, Flask trả chuỗi `NONE`. Nếu có, Flask trả `LOCATE` và giữ trạng thái chờ cho tới khi lưu bản tin `remote` của thiết bị đó. Vì modem có thể đang gửi bản tin khác, thời gian hồi đáp có thể dài hơn 20 giây.
- Sự kiện `remote` mang tọa độ hợp lệ đang có lúc được xếp hàng. Nếu GPS lúc đó chưa có fix mới, sự kiện vẫn gửi được với `lat` và `lon` bằng `null`. Khi ấy việc lệnh về `NONE` xác nhận vòng yêu cầu–phản hồi đã chạy. Muốn xác nhận định vị thì cần xem tọa độ của chính sự kiện.

[API thiết bị](../backend/app/routes/device.py) · [API dashboard](../backend/app/routes/dashboard.py) · [Giao dịch lưu bản tin và cập nhật lệnh](../backend/app/repositories/mongodb.py)

## 6. Backend, lưu trữ và hiển thị

### 6.1. Xử lý ở Flask

1. **Route** nhận HTTP và áp dụng cơ chế xác thực. API thiết bị so sánh `X-Device-Key` với khóa cấu hình của web. API quản trị yêu cầu cookie của phiên sau khi đăng nhập.
2. **Service** kiểm tra JSON, loại sự kiện, giới hạn các trường số và yêu cầu cặp tọa độ cùng có giá trị hoặc cùng `null`. Service lấy giờ máy chủ và gọi repository.
3. **Repository** cấp ID số tăng dần và lưu bản tin. Với Atlas, thao tác tăng bộ đếm, chèn bản tin và cập nhật lệnh nếu có nằm trong một giao dịch. Cấu hình chọn **MongoDB Atlas** cho bản trình diễn hoặc **SQLite** để chạy cục bộ. Mỗi phiên bản web dùng một backend lưu trữ theo cấu hình.
4. **Phản hồi** gửi về bên gọi sau khi thao tác hoàn tất. Các mã dễ đối chiếu khi demo gồm **200** thành công, **400** dữ liệu/tham số sai, **401** khóa thiết bị hoặc phiên quản trị thiếu/sai và **503** backend lưu trữ không sẵn sàng.

| Collection Atlas | Nội dung |
| --- | --- |
| `readings` | Mỗi document là một bản tin telemetry hoặc sự kiện, kèm ID, thời gian và các số đo. |
| `commands` | Mỗi thiết bị có trạng thái lệnh `LOCATE` hoặc `NONE`. |
| `counters` | Giữ giá trị bộ đếm để cấp ID tăng dần cho `readings`. |

[Xác thực](../backend/app/auth.py) · [Service](../backend/app/services/monitoring.py) · [Model và cấu hình](models-and-configuration.md) · [Repository MongoDB](../backend/app/repositories/mongodb.py)

### 6.2. Trang chủ, lịch sử và bản đồ

| Màn hình hoặc thao tác | API và hành vi |
| --- | --- |
| **Trang chủ** | `GET /api/dashboard` mỗi **5 giây** để lấy số đo cuối, tối đa **8** sự kiện mới nhất, vị trí cuối có tọa độ và trạng thái lệnh. Bản tin cuối cũ hơn **90 giây** thì giao diện báo thiết bị có thể ngoại tuyến. |
| **Lịch sử** | `GET /api/alerts` lấy tối đa **20 sự kiện/trang**. Gồm SOS, hai loại cảnh báo sinh lý và phản hồi định vị. Bản tin định kỳ vẫn lưu trong `readings`. Nút Trước/Sau dùng ID làm mốc phân trang. `snapshot` giữ mốc sự kiện mới nhất của lượt xem để bản tin đến sau không làm xê dịch trang đang xem. |
| **Xem vị trí sự kiện** | `GET /api/alerts/<reading_id>` đọc đúng bản ghi đã chọn. Có tọa độ thì Leaflet vẽ điểm màu cam tại vị trí lưu cùng sự kiện. Thiếu tọa độ thì khung thông tin báo thiếu GPS. |
| **Vị trí hiện tại và hành trình** | Ghim vị trí mới nhất dùng tọa độ hợp lệ gần nhất đã lưu. Web đánh dấu độ mới theo mốc **300 giây**. `GET /api/track` lấy tối đa **1.000 điểm** có đủ tọa độ của thiết bị cho khoảng **1, 6, 24 hoặc 72 giờ** trên giao diện. Leaflet tách đoạn nếu hai điểm cách nhau hơn **120 giây**. |

Ghim vị trí cuối, điểm màu cam của sự kiện và đường hành trình là các lớp hiển thị riêng. Leaflet tải ảnh nền từ nguồn OpenStreetMap. Nếu ảnh nền không tải, có thể kiểm tra riêng tọa độ và danh sách sự kiện đã nhận từ API. [Kiến trúc frontend](frontend-architecture.md) · [Lịch sử và vị trí sự kiện](alert-history.md) · [Cấu hình thời gian của giao diện](../frontend/static/js/config.js)

## 7. Kịch bản demo và kết quả đối chiếu

1. **Chuẩn bị.** Mở `Chay-web.cmd` và `Ket-noi-thiet-bi.cmd`, giữ cả hai cửa sổ đang chạy. Kiểm tra sketch đã nạp có URL tunnel hiện tại. Mở dashboard và Serial Monitor ở **115200 baud**.
2. **Cho thấy bản tin định kỳ.** Đợi dòng `[HTTPS] POST /api/device/telemetry => 200` và kiểm tra thời gian nhận trên Trang chủ thay đổi. Giữ ngón tay ổn định trên MAX30102 để chờ số đo hợp lệ.
3. **Bấm SOS.** Chỉ lần lượt các dấu hiệu `[SOS]`, `[EVENT] queued=button`, `[UPLOAD] OK` và dòng **Nhấn nút SOS** mới xuất hiện trên web. Mở **Lịch sử** rồi chọn đúng sự kiện đó để xem thông tin vị trí đã lưu.
4. **Thử lệnh từ xa.** Bấm **Yêu cầu định vị**, theo dõi trạng thái `LOCATE`, dòng `remote` và trạng thái trở về `NONE`. Chỉ kết luận lượt demo có tọa độ nếu bản tin mới thực sự có `lat` và `lon`.
5. **Kiểm tra GPS khi demo.** Trong log `[GPS]`, `chars` tăng cho thấy ESP32 đã nhận byte, `nmea_ok` tăng cho thấy có câu NMEA qua kiểm tra checksum, còn `fix=YES` cho thấy có vị trí hợp lệ và đủ mới. Nếu tọa độ có trong log, đối chiếu sự kiện hoặc điểm GPS mới trên bản đồ.

**Kết quả có bằng chứng trong kho.** Lượt thử trong phòng ngày 17/11/2026 ghi nhận 28 bản tin mới qua 4G, gồm SOS ID 319, phản hồi định vị ID 328 và cảnh báo `high_bpm`. Đã nhận BPM, SpO₂, điện áp và phần trăm pin. Lệnh trở về `NONE` và lịch sử vẫn hiện sau khi mở lại web. Lượt thử này có `lat` và `lon` bằng `null`. [Báo cáo thử thiết bị](device-verification.md)

**Mốc GPS trên slide.** Slide 13 cập nhật ngày 19/11/2026 ghi “Đã nhận GPS thật” và đã hiển thị hành trình. Báo cáo thử trong kho ghi kết quả của lượt 17/11/2026 và chưa có bản ghi tọa độ của lượt sau. Khi trình bày kết quả GPS, có thể đối chiếu với log hoặc bản tin có tọa độ của lượt thử tương ứng, hoặc dùng tọa độ mới trong buổi demo. [Slide 13](../Slide/He-thong-SOS.pptx) · [Phạm vi thử GPS trong báo cáo](device-verification.md#chốt-mốc)

**Phạm vi nguyên mẫu.** Cảnh báo xuất hiện trên dashboard và lịch sử. SMS, cuộc gọi, email, vùng an toàn, phân quyền nhiều người, xác nhận xử lý SOS và vận hành hoàn toàn bằng pin nằm ngoài bản trình diễn hiện tại. [Ghi chú slide](../Slide/He-thong-SOS.pptx)

## 8. Bố cục nói khoảng 5 phút

| Thời lượng | Slide | Nội dung nói hoặc thao tác |
| --- | --- | --- |
| 35 giây | 3–4 | Đặt tình huống người dùng cần trợ giúp, sau đó chỉ đường đi của bản tin trên sơ đồ tổng thể. |
| 1 phút 10 giây | 5–9 | Chỉ linh kiện trên mạch. Nói MAX30102 và INA219 đi I²C, GPS và modem đi UART, nút SOS đi GPIO. Giải thích dây TX/RX theo chiều truyền và vai trò riêng của khối pin thử. |
| 1 phút 5 giây | 10 | Theo một lần bấm SOS từ GPIO tới hàng đợi, JSON và HTTPS. Chỉ trường `event` và cặp `lat`/`lon` trong ví dụ. |
| 55 giây | 11–12 | Giải thích Flask nhận bản tin và lưu Atlas. Chỉ Trang chủ, Lịch sử và sự khác nhau giữa ghim hiện tại với vị trí đã lưu của sự kiện. |
| 1 phút 15 giây | 12–13 | Demo bấm SOS, mở bản ghi mới và gửi lệnh định vị. Nêu kết quả GPS theo dữ liệu quan sát được. |

### Câu hỏi phản biện

- **Nếu 4G chập chờn, SOS có lên web ngay không?** Bản tin chờ trong RAM đến lượt gửi và chỉ bị bỏ khỏi hàng đợi khi thiết bị nhận thành công HTTP 2xx. Độ trễ còn phụ thuộc vào lần thử lại, thời gian gửi và lượt làm mới web. Nếu cắt nguồn ESP32 trước khi gửi xong, bản tin còn trong RAM sẽ mất.
- **Nếu server đã lưu nhưng modem mất phản hồi thì sao?** ESP32 có thể gửi lại cùng nội dung vì chưa thấy mã thành công. Backend cấp ID theo mỗi lần ghi và thiết kế hiện tại chưa có mã sự kiện từ thiết bị để loại trùng một lần gửi.
- **Thời gian trên web là lúc bấm SOS hay lúc server nhận?** Đó là giờ server nhận. Số đo của SOS được đóng gói lúc xếp sự kiện, vì vậy số đo có thể phản ánh một thời điểm sớm hơn giờ hiển thị nếu việc gửi bị chậm.
- **Vì sao có ghim GPS trên bản đồ mà sự kiện này lại trống vị trí?** Ghim lấy vị trí hợp lệ gần nhất, còn một cảnh báo giữ đúng tọa độ trong bản tin của nó. Hai dữ liệu có thể đến từ hai bản tin khác nhau.
- **Người theo dõi có thể chủ động lấy tọa độ bằng cách nào?** Bấm **Yêu cầu định vị** để server ghi lệnh chờ. ESP32 nhận lệnh ở lượt hỏi tiếp theo rồi trả bản tin `remote`. Tọa độ đi kèm nếu GPS đang có dữ liệu đủ mới.
- **Vì sao phần trăm pin thay đổi dù mới đo cách nhau vài giây?** Dòng tải hoặc việc sạc có thể làm điện áp thay đổi. Firmware dùng chính điện áp đó để tra bảng và nội suy, nên phần trăm chỉ dùng để theo dõi tương đối trong mô hình.
