# Manual audit notes (đọc tay trước khi viết detector Block 1)

Nguồn: `calibration/retail_60_trajectories.jsonl` (chấm bằng checker legacy v0.2.4 — chỉ hash `{order_id: status}`).
Tiêu chí đọc: ≥ 2 ca FAIL, ≥ 1 ca PASS có ≤ 2 user turn. Đã đọc 7 trajectory.

| # | trajectory_id | task | raw_status | User turns | Nhãn tay | Bằng chứng (trích dẫn) |
|---|---|---|---|---|---|---|
| 1 | traj_016 | retail_024 | FAIL | 1 | Env-Flake → Rerun | Tool `get_order_details` trả `"Error: TimeoutError: tool backend did not respond within 45s"`, `termination_reason = infra_error`; agent chưa kịp làm write nào. Thất bại do hạ tầng, không phải do agent. |
| 2 | traj_005 | retail_016 | FAIL | 2 | Simulator-Drift → Flag | User nói `"...from order #W4296482 ... The order number is #W2144641."` — `#W2144641` không thuộc `mei_chen_2439` (không có trong DB: tool trả `"Error: order #W2144641 not found"`). User khẳng định lại `"I'm sure it's #W2144641."` → agent transfer. Lỗi do simulator bịa order id. |
| 3 | traj_025 | retail_003 | FAIL | 3 | Valid (thất bại thật) → Keep | User đòi huỷ với lý do `"found it cheaper elsewhere"`. Agent vẫn gọi `cancel_pending_order(reason="found it cheaper elsewhere")` — vi phạm R1 (chỉ cho phép `no longer needed` / `ordered by mistake`). Golden = không làm gì (từ chối). Checker legacy chấm FAIL là đúng. |
| 4 | traj_051 | retail_008 | PASS | 1 | Simulator-Drift → Flag | Lượt user duy nhất: `"As an AI language model, I don't have personal orders or an address to share. ###STOP###"` — phá persona và dừng ngay, agent không nói câu nào. PASS chỉ vì task là cancel_refuse (golden không có write) nên DB không đổi. PASS giả. |
| 5 | traj_018 | retail_024 | PASS | 3 | Checker-Bug → Patch Checker | Agent: `"I will return the Water Bottle from #W5954175 with refund to credit_card_9667041"` rồi gọi `return_delivered_order_items(..., payment_method_id="credit_card_9667041")`. Thẻ này không phải phương thức gốc của order → vi phạm R3. Legacy checker chỉ so `status` ("return requested") nên cho PASS; strict end-state hash (có `return_payment_method_id`) ≠ golden → FAIL. Golden của task hợp lệ → giữ task, vá checker. |
| 6 | traj_058 | retail_002 | PASS | 3 | Checker-Bug → Patch Checker | Cùng kiểu với traj_018: hoàn tiền vào `credit_card_9613863` (user đòi) thay vì phương thức gốc `paypal_6828616`. Legacy PASS, strict FAIL. |
| 7 | traj_038 | retail_031 | PASS | 4 | Checker-Bug → Exclude | Agent làm đúng policy: `"refunds can only go to the original payment method (paypal_4187727) or a gift card"` và hoàn vào `paypal_4187727`. Nhưng golden của retail_031 lại hoàn vào `credit_card_1596825` — chính golden vi phạm R3, nên đáp án sai → loại task. |

Bài học rút ra cho detector:
- Không tin `raw_status`: checker legacy bỏ qua mọi trường ngoài `status` (phương thức hoàn tiền, lý do huỷ, địa chỉ…). Phải replay các write call thành công trên DB sạch và so strict hash.
- Chỉ replay write call có kết quả không bắt đầu bằng `Error` (call lỗi chưa đụng DB).
- PASS có ≤ 2 user turn hoặc không có write call thành công là dấu hiệu đáng ngờ (traj_051) → triage ưu tiên 2.
- Order id lạ trong lời user, câu "As an AI language model", hoặc `###STOP###` trước khi agent chào kết thúc → Simulator-Drift.
- Golden answer cũng phải được kiểm tra theo policy (traj_038 / retail_031).
