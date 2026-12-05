# Hợp đồng API — mốc giai đoạn 1

Dùng làm chuẩn khi tách backend và thay cơ sở dữ liệu, bắt đầu từ commit `1fc3c32` ngày 17/11/2026. API giữ cùng origin với trang web. Firmware gọi nhóm endpoint `/api/device/*`.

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
| API nhận vị trí | Header `X-Location-Key` khớp `LOCATION_UPLOAD_KEY`. Khóa trống, sai hoặc thiếu trả 401. |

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

## `POST /api/location`

Nhận JSON tối đa 1024 byte với `device_id` bằng `DEVICE_ID` đã cấu hình, cặp tọa độ `lat`/`lon`, `ts` theo Unix giây và `gps_satellites` nếu có. `ts` là thời điểm đo. Server chấp nhận sai lệch tối đa 30 giây về phía tương lai. Nếu thiếu số vệ tinh hoặc `gps_satellites` bằng 0, server lưu `null`. Trả 200 `{"ok":true}` cho điểm hợp lệ hoặc khi gửi lại cùng mã thiết bị và thời điểm. JSON hoặc số đo sai trả 400.

Điểm vị trí được lưu trong `readings` với `event: "location"` và `ts` theo thời điểm đo. Các document này cung cấp ghim và đường hành trình. Khi một bản tin thiết bị thiếu tọa độ, server chọn điểm đã nhận mới nhất trong 5 phút trước thời điểm bản tin, tính cả điểm có cùng thời điểm. Bản tin lưu trực tiếp `lat`, `lon`, `gps_satellites` và thời điểm đo `location_ts` của điểm đã ghép.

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
- `last_location`: vị trí hợp lệ gần nhất, gồm `device_id`, `lat`, `lon`, `ts`. Nếu lấy từ bản ghi `event: "location"`, kết quả có thêm `gps_satellites`. Vị trí có thể cũ hơn phạm vi `history`. Khi chưa có vị trí, trường này trả `null`.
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
    "has_unresolved": false,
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

`has_unresolved` cho biết còn sự kiện chưa xử lý tính đến `snapshot`, kể cả ở những trang khác.

Tùy chọn gửi `q` để tìm theo tên sự kiện hoặc mã thiết bị. Gửi cả `since` và `until` theo Unix giây để lọc thời điểm phát sinh, dùng `ts` cho sự kiện cũ thiếu `occurred_at`. Khoảng lọc bao gồm `since` và kết thúc trước `until`. Khi lọc, `pagination.filtered` bằng `true` và `has_unresolved` chỉ tính những sự kiện khớp. Giữ các bộ lọc khi chuyển trang hoặc lấy kết quả mới nhất.

`before` và `after` loại trừ nhau; phải có snapshot đi cùng. Snapshot là số nguyên 0…2⁶³−1; cursor là số nguyên 1…snapshot, viết bằng chữ số ASCII. Tham số sai trả 400. `has_previous`/`has_next` quyết định nút điều hướng; cursor không áp dụng trả null. Không trả tổng số trang và không chạy `count_documents` cho mỗi lượt xem. Xem [thiết kế truy vấn](alert-history.md).

## `GET /api/alerts/<reading_id>`

Dùng session admin. Đọc đúng một sự kiện theo ID, kể cả khi đã nằm ngoài 8 sự kiện của Trang chủ hoặc khoảng lịch sử GPS đang chọn. Trả 200, `{"item": <dòng số đo>}` với cùng trường như `/api/status`. Chấp nhận các loại sự kiện của `/api/alerts`. ID không tồn tại hoặc trỏ tới telemetry trả 404 JSON. ID phải là số nguyên ASCII 1…2⁶³−1. Sai định dạng hoặc phạm vi trả 400. Khóa thiết bị không thay thế được session admin.

Tọa độ và thời gian là giá trị đã lưu cùng sự kiện. Khi lat/lon null, API giữ null. MongoDB đọc sự kiện theo khóa `_id`, SQLite đọc theo khóa chính `id`.

## Xử lý sự kiện

- `POST /api/alerts/<reading_id>/resolve` dùng session admin và nhận JSON `{}`. Trả `{"item": <sự kiện>}` với `resolved_at` là thời điểm server ghi nhận xử lý, theo Unix giây. Gửi lại cùng ID giữ thời điểm xử lý đầu tiên. ID hợp lệ nhưng không trỏ tới một sự kiện trong lịch sử trả 404.
- Khi gửi thêm `?snapshot=<snapshot>` vào yêu cầu xử lý một sự kiện, phản hồi có `has_unresolved` cho lịch sử tính đến mốc này. Có thể kèm bộ lọc `q`, `since`, `until` tương ứng với bảng đang mở.
- `POST /api/alerts/resolve-all` dùng session admin và nhận `{"snapshot":"42"}` với `snapshot` lấy từ phân trang lịch sử. Nếu JSON có `q`, `since`, `until`, chỉ đánh dấu những sự kiện khớp bộ lọc có ID đến mốc này. Phản hồi `{"resolved": <số sự kiện vừa xử lý>}`. Gửi lại cùng mốc giữ thời điểm xử lý đã lưu.
- Khi sự kiện đã xử lý, `resolved_at` xuất hiện trong chi tiết, danh sách cảnh báo và lịch sử. Với SOS và cảnh báo nhịp tim hoặc SpO₂, mốc này cũng kết thúc hành trình của sự kiện.
- `GET /api/alerts/<reading_id>/track` dùng session admin. API trả `{"points": [...]}` của thiết bị từ lúc phát sinh SOS hoặc cảnh báo nhịp tim, SpO₂ đến lúc xử lý. Với cảnh báo đang mở, API lấy điểm đến thời điểm hiện tại. ID không tương ứng với một cảnh báo được hỗ trợ sẽ trả 404.

## Dạng sóng PPG của SOS

- `POST /api/device/telemetry?waveform=1` dùng cùng khóa thiết bị và JSON như bản tin thường. Với `event: "button"`, Flask lưu SOS và trả `text/plain` dạng `SOS-ID=42\n`. Các yêu cầu gửi SOS không dùng tham số này tiếp tục nhận `{"ok": true}`.
- `POST /api/device/sos-waveform/<reading_id>` dùng khóa thiết bị. JSON gồm `device_id`, `age_ms` từ 0 đến 120, `quality` là `clean`, `noisy` hoặc `null`, `codec` và `data` Base64. `age_ms` ước tính khoảng từ mẫu cuối tới lúc bấm SOS. Chỉ nhận đoạn sóng cho SOS của đúng `device_id`. Gửi lại cùng ID giữ gói đã lưu đầu tiên. SQLite và MongoDB lưu trong `sos_waveforms`.
- `GET /api/alerts/<reading_id>/waveform` dùng session admin. Trả `{"waveform":null}` khi chưa có đoạn sóng. Khi có dữ liệu, đối tượng `waveform` gồm `samples` với 126 giá trị ADC, `sample_rate_hz` bằng 25, `age_ms` và `quality`.

`ir-raw-v1` lưu mỗi mẫu theo thứ tự byte thấp trước, ba byte cho một mẫu. `ir-delta-v1` lưu mẫu đầu giống chế độ gốc, rồi mã hóa chênh lệch với mẫu liền trước. `ir-delta2-v1` mã hóa chênh lệch giữa hai sai phân liên tiếp, với sai phân đầu bắt đầu từ 0. Các sai phân có dấu dùng ZigZag và varint 7 bit. Log `packed_bytes` đếm số byte nhị phân trước khi đổi sang Base64. `json_bytes` đếm phần thân JSON gửi qua modem.

## `GET /api/track?device_id=ngoc-01&hours=24`

Dùng session admin. `device_id` mặc định `ngoc-01`, dài 1–64; `hours` là số nguyên 1–168, mặc định 24. Sai tham số trả HTTP 400.

HTTP 200:

```json
{"device_id":"ngoc-01","hours":24,"points":[]}
```

Chỉ lấy điểm có đủ lat/lon, đúng thiết bị và nằm trong khoảng yêu cầu. Mỗi điểm gồm `id`, `ts`, `lat`, `lon`, `gps_satellites`, `event`. Với lịch sử chỉ có bản tin ESP32, lấy tối đa 1000 dòng mới nhất theo ID rồi trả theo ID tăng dần. Khi có điểm `event: "location"`, trộn theo thời gian đo và giữ tối đa 1000 điểm cuối. Tọa độ sao vào bản tin từ điểm đã có không tạo thêm điểm trùng trên hành trình. Nếu chưa có điểm nào, trả mảng rỗng.

Trang chủ thêm `scope=sos` để xem đường đi của SOS mới nhất trên thiết bị. Kết quả có thêm `sos` gồm `id`, `started_at` và `resolved_at`. Khi SOS đang mở, chỉ lấy điểm từ lúc phát sinh trong khoảng đã chọn. Khi SOS mới nhất đã xử lý, trả `points: []`. Nếu thiết bị chưa có SOS, `sos` bằng `null` và vẫn trả hành trình trong khoảng đã chọn.

## Lưu ý cho giai đoạn sau

- API hiện tập trung một thiết bị; cần thiết kế bộ lọc status khi mở rộng nhiều thiết bị.
- Đã xử lý ở giai đoạn 2: JSON sai dạng ở `/api/command`, `event` là list/object và số nguyên quá lớn trả 400 thay vì có thể gây 500. Các yêu cầu hợp lệ giữ nguyên cấu trúc phản hồi. Với command không phải JSON object (kể cả null/JSON hỏng), thông báo lỗi được thống nhất thành `JSON required`.
- Lệnh chưa có ID/ack riêng; quy tắc hiện tại là bản tin `remote` thành công xóa lệnh đang chờ.
- Khi chuyển MongoDB cần giữ ID/thứ tự, Unix giây, null, số 0, đơn vị và các phản hồi xác thực/lệnh ở trên.
