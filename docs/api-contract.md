# Hợp đồng API — mốc giai đoạn 1

Ghi nhận hành vi của commit `1fc3c32`, ngày 17/11/2026. Dùng làm chuẩn khi tách backend và thay cơ sở dữ liệu. API giữ cùng origin với trang web; firmware chỉ gọi hai endpoint `/api/device/*`.

## Xác thực và trang web

| Yêu cầu | Hành vi hiện tại |
|---|---|
| `GET /login` | HTML đăng nhập, HTTP 200 |
| `POST /login` | Form field `password`; đúng: tạo session admin và redirect `/` (302); sai: HTML lỗi, 401 |
| `POST /logout` | Xóa session và redirect `/login` (302) |
| `GET /` | Có session: dashboard HTML 200; chưa đăng nhập: redirect `/login` |
| `GET /history` | Có session: trang lịch sử HTML 200; chưa đăng nhập: redirect `/login` |
| API dành cho admin | Thiếu session: 401, `{"error":"login required"}` |
| API dành cho thiết bị | Header `X-Device-Key`; sai/thiếu: 401, `{"error":"device unauthorized"}` |

## `POST /api/device/telemetry`

Thiết bị gửi JSON object, dùng xác thực bằng khóa thiết bị. Ví dụ dữ liệu hoàn toàn giả để mô tả cấu trúc:

```json
{
  "device_id": "ngoc-01",
  "event": "button",
  "lat": null,
  "lon": null,
  "gps_satellites": 0,
  "bpm": 72,
  "spo2": 98,
  "battery_pct": 80.4,
  "battery_voltage": 4.004,
  "current_ma": 0.6
}
```

| Trường | Hành vi/giới hạn hiện tại |
|---|---|
| `device_id` | Chuỗi sau khi chuyển kiểu; độ dài 1–64; thiếu bị từ chối |
| `event` | `telemetry` (mặc định), `button`, `low_bpm`, `high_bpm`, `low_spo2`, `remote` |
| `lat`, `lon` | Cùng có giá trị hoặc cùng null; vĩ độ −90…90, kinh độ −180…180 |
| `gps_satellites` | 0…100 |
| `bpm` | 0…300 |
| `spo2`, `battery_pct` | 0…100 |
| `battery_voltage` | 0…100 V; đây là giới hạn API hiện tại, không phải thang pin LiPo |
| `current_ma` | −10000…10000 mA |
| `signal_quality` | Tùy chọn. `clean` hoặc `noisy` là kết quả PPGNet trên thiết bị. Bỏ trống hoặc `null` nếu thiết bị chưa có kết quả. API dashboard trả `null` cho bản tin cũ. |
| `severity` | Tùy chọn cho `low_bpm`, `high_bpm` và `low_spo2`. `warning` là cảnh báo thường và `urgent` là cảnh báo khẩn. Bản tin cũ có thể thiếu trường. |
| `event_age_s` | Tùy chọn cho sự kiện. Số giây nguyên từ khi ESP32 xếp sự kiện đến khi bắt đầu gửi. Backend dùng để ước tính `occurred_at` theo Unix giây. |

Các chỉ số không gửi hoặc gửi null được lưu thành null; số 0 được giữ nguyên. Hiện API chuyển chuỗi số hợp lệ thành số. NaN/Infinity và giá trị ngoài giới hạn bị từ chối. Trường lạ được bỏ qua.

- Thành công: HTTP 200, `{"ok":true}`.
- JSON sai dạng hoặc trường không hợp lệ: HTTP 400, `{"error":"..."}`.
- `ts` do backend gán bằng thời điểm nhận, đơn vị Unix giây; giá trị `ts` do thiết bị gửi không được dùng.
- Kết quả đọc sự kiện trả `occurred_at` nếu có thời gian ước tính. Với dữ liệu cũ trường này là `null` và web hiển thị `ts`. Số đo và vị trí vẫn là bản chụp lúc ESP32 tạo sự kiện.
- ID số tăng dần do cơ sở dữ liệu cấp.
- `event=remote` được lưu thành công sẽ đưa lệnh của thiết bị đó về `NONE` trong cùng transaction.

## `GET /api/device/command?device_id=ngoc-01`

Dùng khóa thiết bị. HTTP 200, `Content-Type: text/plain`, thân phản hồi là chính xác `NONE` hoặc `LOCATE`.

Lệnh chưa có trả `NONE`. Việc đọc lệnh không xóa lệnh; backend tiếp tục trả `LOCATE` cho đến khi nhận thành công bản tin `event=remote` của cùng thiết bị. Thiết bị có thể gửi bản tin định kỳ trong lúc lệnh vẫn chờ.

## `POST /api/command`

Dùng session admin. JSON:

```json
{"device_id":"ngoc-01","command":"LOCATE"}
```

`device_id` mặc định là `ngoc-01`, dài 1–64 ký tự sau chuyển kiểu. Hiện chỉ hỗ trợ `LOCATE`. Gọi lặp sẽ cập nhật một dòng lệnh của cùng thiết bị.

- Thành công: 200, `{"ok":true,"message":"Đã xếp lệnh; chờ thiết bị kết nối"}`.
- Lệnh hoặc ID không hợp lệ: 400, `{"error":"..."}`.

## `GET /api/status`

Dùng session admin. JSON chứa:

- `latest`: số đo có ID lớn nhất, hoặc null.
- `history`: tối đa 150 số đo, ID giảm dần.
- `last_location`: vị trí hợp lệ gần nhất theo ID, gồm `device_id`, `lat`, `lon`, `ts`; có thể cũ hơn phạm vi `history`, hoặc null.
- `alerts`: tối đa 20 dòng có `event != telemetry`, ID giảm dần.
- `commands`: các dòng `device_id`, `cmd` đang lưu, gồm cả `NONE`.
- `now`: Unix giây của backend.

Một dòng số đo có các trường `id`, `device_id`, `ts`, `event`, `lat`, `lon`, `gps_satellites`, `bpm`, `spo2`, `battery_pct`, `battery_voltage`, `current_ma`.

Endpoint này hiện tổng hợp tất cả thiết bị; không có bộ lọc `device_id`. API cũ được giữ để tương thích. Trang chủ hiện dùng `/api/dashboard` dưới đây.

## `GET /api/dashboard`

Dùng session admin. Các trường giống `/api/status`, nhưng không có `history` và chỉ có tối đa **8** `alerts`. Chỉ đọc một số đo mới nhất cho `latest`. Trang chủ tải lại mỗi 5 giây và coi bản tin cũ hơn 90 giây là có thể ngoại tuyến; không cần tải lại 150 số đo cho mỗi lần polling.

## `GET /api/alerts`

Dùng session admin. Lấy `button`, `low_bpm`, `high_bpm`, `low_spo2` và `remote` theo ID giảm dần. Mỗi lần trả tối đa **20** dòng.

Lần đầu gọi không có query string. Phản hồi:

```json
{
  "items": [],
  "pagination": {
    "page_size": 20,
    "snapshot": 0,
    "has_previous": false,
    "has_next": false,
    "previous_after": null,
    "next_before": null
  }
}
```

Khi có dữ liệu, `items` có cùng trường như một dòng số đo của `/api/status`. `snapshot` là ID sự kiện mới nhất tại lần mở lịch sử, bằng 0 nếu trống. Giữ nguyên mốc này khi chuyển trang:

- Xem cũ hơn: `?snapshot=<snapshot>&before=<next_before>`.
- Xem mới hơn: `?snapshot=<snapshot>&after=<previous_after>`.
- Về mới nhất: gọi lại không có query string.

`before` và `after` loại trừ nhau; phải có snapshot đi cùng. Snapshot là số nguyên 0…2⁶³−1; cursor là số nguyên 1…snapshot, viết bằng chữ số ASCII. Tham số sai trả 400. `has_previous`/`has_next` quyết định nút điều hướng; cursor không áp dụng trả null. Không trả tổng số trang và không chạy `count_documents` cho mỗi lượt xem. Xem [thiết kế truy vấn](alert-history.md).

## `GET /api/alerts/<reading_id>`

Dùng session admin. Đọc đúng một sự kiện theo ID, kể cả khi đã nằm ngoài 8 sự kiện của Trang chủ hoặc khoảng lịch sử GPS đang chọn. Trả 200, `{"item": <dòng số đo>}` với cùng trường như `/api/status`. Chấp nhận các loại sự kiện của `/api/alerts`. ID không tồn tại hoặc trỏ tới telemetry trả 404 JSON. ID phải là số nguyên ASCII 1…2⁶³−1. Sai định dạng hoặc phạm vi trả 400. Khóa thiết bị không thay thế được session admin.

Tọa độ và thời gian là giá trị đã lưu cùng sự kiện. Khi lat/lon null, API giữ null; không thay bằng vị trí mới nhất. MongoDB đọc theo khóa `_id`, SQLite đọc theo khóa chính `id`; không tải toàn bộ lịch sử để tìm sự kiện. Đây là API chỉ đọc, không tạo bản tin, không sửa lệnh thiết bị và không yêu cầu schema/index mới.

## `GET /api/track?device_id=ngoc-01&hours=24`

Dùng session admin. `device_id` mặc định `ngoc-01`, dài 1–64; `hours` là số nguyên 1–168, mặc định 24. Sai tham số trả HTTP 400.

HTTP 200:

```json
{"device_id":"ngoc-01","hours":24,"points":[]}
```

Chỉ lấy các dòng có đủ lat/lon, đúng thiết bị, `ts >= now - hours*3600`. Lấy tối đa 1000 dòng có ID lớn nhất rồi trả theo ID tăng dần. Mỗi điểm gồm `id`, `ts`, `lat`, `lon`, `gps_satellites`, `event`. Không có GPS trả mảng rỗng.

## Lưu ý cho giai đoạn sau

- API hiện tập trung một thiết bị; cần thiết kế bộ lọc status khi mở rộng nhiều thiết bị.
- Đã xử lý ở giai đoạn 2: JSON sai dạng ở `/api/command`, `event` là list/object và số nguyên quá lớn trả 400 thay vì có thể gây 500. Các yêu cầu hợp lệ giữ nguyên cấu trúc phản hồi. Với command không phải JSON object (kể cả null/JSON hỏng), thông báo lỗi được thống nhất thành `JSON required`.
- Lệnh chưa có ID/ack riêng; quy tắc hiện tại là bản tin `remote` thành công xóa lệnh đang chờ.
- Khi chuyển MongoDB cần giữ ID/thứ tự, Unix giây, null, số 0, đơn vị và các phản hồi xác thực/lệnh ở trên.
