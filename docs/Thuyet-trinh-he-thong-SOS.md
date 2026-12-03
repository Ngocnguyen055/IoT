# Lời thuyết trình hệ thống cảnh báo SOS qua 4G

**Nhóm 12** · Khoảng 4 phút cho lời nói, chưa tính thời gian chờ khi demo. [Slide Hệ thống SOS](../slide/He-thong-SOS.pptx)

## Slide 3–4 · Bài toán và cách hệ thống hoạt động

> Thưa thầy, nhóm em làm một thiết bị gửi cảnh báo khi người dùng cần trợ giúp. Người dùng bấm nút SOS trên thiết bị, còn người theo dõi có thể mở web để thấy cảnh báo, thời gian và vị trí nếu đã có tọa độ.
>
> Luồng đi như thế này. ESP32 đọc nút và các cảm biến. Modem đưa dữ liệu qua mạng 4G đến máy chủ Flask. Máy chủ lưu dữ liệu vào MongoDB Atlas để web hiển thị và xem lại.

## Slide 5–9 · Giới thiệu mạch

*Chỉ lần lượt các linh kiện trên mạch khi nói.*

> ESP32 là bộ điều khiển chính. Cảm biến MAX30102 đọc tín hiệu ở đầu ngón tay để ước tính nhịp tim và độ bão hòa oxy, tức SpO₂. INA219 đo điện áp và dòng điện. NEO-6M là bộ thu GPS, còn A7670C đảm nhiệm kết nối 4G.
>
> Trên sơ đồ, ESP32 đọc hai cảm biến qua I²C. GPS và modem dùng hai cổng UART riêng. GPS gửi dữ liệu theo định dạng NMEA, còn ESP32 gửi lệnh AT để điều khiển modem. Nút SOS nối vào chân GPIO để ESP32 nhận biết khi có người bấm.

## Slide 10 · Khi bấm nút SOS

> Bình thường, thiết bị gửi số đo định kỳ. Khi bấm nút, ESP32 gom sự kiện SOS và các số đo đang có thành một bản tin JSON rồi ưu tiên gửi. Modem dùng mạng 4G để kết nối Internet và dùng HTTPS để gửi bản tin. Cloudflare Tunnel chuyển yêu cầu về Flask trên máy tính.
>
> Thiết bị cũng có thể cảnh báo tự động khi nhịp tim quá cao, quá thấp hoặc SpO₂ giảm dưới ngưỡng cài đặt.

### Edge AI đánh giá chất lượng tín hiệu PPG

> Khi đặt ngón tay lên MAX30102, cảm biến thu tín hiệu quang gọi là PPG. Nhóm em dùng **PPGNet** của **Somkene Onwusika**, một mạng nơ-ron tích chập một chiều (CNN 1D) đã được huấn luyện sẵn trên bộ dữ liệu PPG-DaLiA. Mô hình đọc khoảng 8 giây tín hiệu và phân loại thành **ổn định** hoặc **có nhiễu**.
>
> Để đưa mô hình lên mạch, nhóm em tải trọng số đã học từ GitHub. Script Python chuyển trọng số sang file header C++. Nhóm em dùng Arduino IDE để biên dịch và nạp chung với firmware. Khi đo, ESP32 tự chạy mô hình ngay trên mạch nên phần này gọi là Edge AI.
>
> Khi tín hiệu có nhiễu, web nhắc người dùng giữ yên tay và đo lại. Kết quả AI cũng được lưu cùng cảnh báo nhịp tim hoặc SpO₂ để lúc xem lại, người theo dõi biết chất lượng tín hiệu lúc cảnh báo phát sinh.

*Bản gốc là file `ppgnet.pt`. Trong dự án, `scripts/prepare_ppgnet.py` tạo `ppgnet_model.local.h` cạnh file firmware.* [Nguồn PPGNet trên GitHub](https://github.com/onwusikasomkenechukwu/ppg-sqi-cnn) · [Hướng dẫn chuẩn bị mô hình](../firmware/ESP32_Firmware/README.md#chuẩn-bị-mô-hình-một-lần)

### Giao thức và dữ liệu trên từng đoạn

*Dùng bảng này để trả lời nếu thầy hỏi kỹ hơn về đường đi của dữ liệu.*

| Đường giao tiếp | Giao thức hoặc cách kết nối | Giải thích ngắn |
| --- | --- | --- |
| MAX30102 và INA219 ↔ ESP32 | **I²C** | SDA truyền dữ liệu, SCL tạo nhịp. Mỗi cảm biến dùng một bus riêng trên mạch. |
| GPS NEO-6M → ESP32 | **UART + NMEA** | UART truyền từng byte. NMEA quy định cách viết các dòng dữ liệu GPS, gồm tọa độ khi đã định vị được. |
| ESP32 ↔ modem A7670C | **UART + lệnh AT** | ESP32 ra lệnh cho modem kiểm tra mạng và gửi bản tin. Modem trả kết quả để ESP32 biết gửi có thành công hay không. |
| Nút SOS → ESP32 | **GPIO** | Khi nhấn, chân tín hiệu chuyển từ mức cao xuống mức thấp. ESP32 dựa vào thay đổi đó để ghi sự kiện. |
| Modem → Flask qua Cloudflare | **4G LTE + HTTPS + JSON** | 4G cho modem đường ra Internet. HTTPS bảo vệ kết nối. JSON chứa các trường như mã thiết bị, loại sự kiện, số đo và tọa độ nếu có. |
| Trình duyệt ↔ Flask | **API HTTP** | Trình duyệt dùng GET để đọc dữ liệu và POST khi người theo dõi bấm **Yêu cầu định vị**. |
| Flask ↔ MongoDB Atlas | **PyMongo** | Flask dùng thư viện này để lưu bản tin và truy vấn lại lịch sử khi web yêu cầu. |

ESP32 dùng **POST** để gửi dữ liệu và **GET** để hỏi xem có lệnh đang chờ hay không. Cả hai yêu cầu đều kèm khóa thiết bị để Flask xác thực. [Chi tiết API](api-contract.md)

## Slide 11–12 · Người theo dõi thấy gì trên web

> Trang chủ hiện số đo mới nhất và các cảnh báo gần đây. Mỗi sự kiện có một bản ghi riêng trong Lịch sử. Khi mở một sự kiện, vị trí màu cam trên bản đồ là tọa độ đã lưu cùng sự kiện đó. Ghim vị trí gần nhất có thể đến từ một bản tin khác.
>
> Người theo dõi cũng có thể bấm **Yêu cầu định vị**. Ở lần kiểm tra lệnh tiếp theo, thiết bị gửi phản hồi và kèm tọa độ nếu đang có dữ liệu đủ mới.

### Theo dõi hành trình (tracking)

> Mỗi điểm vị trí lưu trong MongoDB có vĩ độ, kinh độ và thời gian ghi nhận. Web nối các điểm của thiết bị theo thứ tự thời gian để vẽ đường đi. Nếu hai điểm liên tiếp cách nhau hơn 2 phút, web ngắt đường tại chỗ đó.
>
> Khi có SOS mới, Trang chủ ưu tiên theo dõi hành trình từ lúc vụ SOS đó phát sinh. Khi người theo dõi bấm **Đã xử lý**, đường đi của vụ việc được ẩn trên Trang chủ. Muốn xem lại, vào **Lịch sử**, chọn sự kiện SOS rồi bấm **Xem hành trình**.

## Slide 13 · Demo và kết quả

**Chuẩn bị trước khi nói.** Mở web, kết nối thiết bị qua 4G và kiểm tra dòng **Gói dữ liệu cuối** đang cập nhật. [Hướng dẫn chạy web](../Huong-dan-chay-web.md)

1. **Cho xem số đo và kết quả Edge AI.** Giữ ngón tay yên trên cảm biến khoảng 8–10 giây rồi đợi bản tin tiếp theo. Chỉ dòng **Chất lượng tín hiệu PPG** trên Trang chủ.
2. **Bấm SOS.** Khi web tự mở sự kiện mới, chỉ thời gian và vị trí nếu có. Nói “Đây là cảnh báo vừa tạo từ nút trên mạch.”
3. **Cho xem hành trình và kết thúc vụ SOS.** Nếu có đủ điểm vị trí, chỉ đường xanh trên bản đồ. Bấm **Đã xử lý**, rồi vào **Lịch sử → chọn SOS → Xem hành trình** để mở lại.
4. **Thử lệnh định vị nếu còn thời gian.** Bấm **Yêu cầu định vị** và mở phản hồi mới. Nếu sự kiện chưa có tọa độ, nói “Thiết bị đã phản hồi lệnh. Lần này hệ thống chưa có tọa độ để lưu cùng sự kiện.”

> Trong lượt thử trong phòng, nhóm em đã nhận 28 bản tin qua 4G, gồm số đo, cảnh báo SOS và phản hồi định vị. GPS trên mạch chưa lấy được tọa độ trong lượt đó. Phần đã xác nhận là khi bấm nút thật, cảnh báo lên web và có thể mở lại từ lịch sử.

*Nếu dùng kết quả GPS trên slide 13, đối chiếu với bản tin có tọa độ từ bộ GPS trên mạch của đúng lượt thử đó.* [Báo cáo thử thiết bị](device-verification.md#chốt-mốc)

## Nếu thầy hỏi thêm

- **Mạng 4G chập chờn thì sao?** Thiết bị giữ SOS trong bộ nhớ để thử gửi lại. Nếu thiết bị mất nguồn trước khi gửi xong, bản tin đang chờ có thể mất.
- **Có ghim trên bản đồ mà sự kiện lại trống vị trí là sao?** Ghim hiển thị vị trí hợp lệ gần nhất. Chi tiết sự kiện lấy tọa độ đã lưu cùng bản ghi cảnh báo. Điểm vị trí gửi đến sau có thể cập nhật ghim trên bản đồ.
- **Phần trăm pin lấy từ đâu?** Thiết bị ước tính từ điện áp đo được, nên con số có thể thay đổi theo tải hoặc khi sạc.
