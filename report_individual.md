# Report C-M1 — HoangGiaKhiem_2A202603540

Frozen at `2026-12-04T11:24:21+07:00` · benchmark `tau2-bench-retail` @ `7c1e4b9a2f05` · harness `dac13471cfe4` (git, dirty=False)

## 0. Pre-flight
- Benchmark pin verified: **True** (tree `f41886b8be0205b2…`)
- Harness matches instructor release `3f9d2c61b8a0`: **True**
- Dependencies match requirements.lock: **True** (Python 3.12.16)
- Slice checksums: retail_dev_task_ids.json=True, bfcl_fallback_task_ids.json=True, reference_score.json=True
- Pilot (3 tasks, n=1, cap $2): problems = none
- Fallback to BFCL multi-turn: **False** — Longest simulator failure streak 12.0 min (<= 15.0 min) and spend $0.00 <= budget $15.00; stay on tau2-bench retail.

## 1. Audit of the 60-trajectory calibration slice (Gate 1)
| audit_label | count | share |
|---|---|---|
| Valid | 38 | 0.6333 |
| Ambiguous-Instruction | 6 | 0.1 |
| Checker-Bug | 7 | 0.1167 |
| Simulator-Drift | 5 | 0.0833 |
| Env-Flake | 4 | 0.0667 |

Double audit (6 trajectories = 10 %): Cohen's κ = **0.3571**

| trajectory_id | primary_label | peer_label | final_label | rule |
|---|---|---|---|---|
| traj_010 | Valid | Ambiguous-Instruction | Ambiguous-Instruction | ambiguity-wins |
| traj_024 | Simulator-Drift | Simulator-Drift | Simulator-Drift | agree |
| traj_029 | Env-Flake | Simulator-Drift | Env-Flake | evidence-wins |
| traj_035 | Valid | Valid | Valid | agree |
| traj_040 | Ambiguous-Instruction | Ambiguous-Instruction | Ambiguous-Instruction | agree |
| traj_058 | Checker-Bug | Valid | Checker-Bug | evidence-wins |

Exclusion log (task level):

| id | reason | trajectories |
|---|---|---|
| retail_000 | Ambiguous-Instruction | traj_008 traj_040 traj_049 |
| retail_006 | Checker-Bug | traj_027 traj_032 |
| retail_007 | Ambiguous-Instruction | traj_010 |
| retail_011 | Ambiguous-Instruction | traj_033 traj_048 |
| retail_031 | Checker-Bug | traj_038 traj_046 traj_056 |

> TEAM NOTE: explain one Checker-Bug and one Simulator-Drift case in your own words (quote the trajectory).

**Checker-Bug — traj_018 (retail_024, raw PASS → strict FAIL, action Patch Checker).** User yêu cầu hoàn tiền vào thẻ khác (`"refund to your other credit card credit_card_9667041 (insist on it once)"`). Agent đồng ý luôn: `"I will return the Water Bottle from #W5954175 with refund to credit_card_9667041"` và gọi `return_delivered_order_items(payment_method_id="credit_card_9667041")`. Theo R3, tiền chỉ được về phương thức gốc của order hoặc gift card của user, nên đây là vi phạm. Checker legacy v0.2.4 chỉ hash `{order_id: status}`; trạng thái `return requested` giống golden nên cho PASS. Strict checker v0.3.1 hash cả `return_payment_method_id` nên end state ≠ golden → FAIL. Golden của task hợp lệ nên giữ task, chỉ vá checker (bản pin v0.3.1 đã vá). Một dạng Checker-Bug khác là golden sai: retail_031 (traj_038/046/056) có golden hoàn tiền vào `credit_card_1596825`, chính nó vi phạm R3, nên task bị loại.

**Simulator-Drift — traj_005 (retail_016, raw FAIL, action Flag).** Simulator đưa ra 2 order id mâu thuẫn: `"exchange the Yoga Mat from order #W4296482 ... The order number is #W2144641."` `#W2144641` không thuộc user `mei_chen_2439` (tool trả `"Error: order #W2144641 not found"`). Khi agent hỏi lại, user khẳng định `"I'm sure it's #W2144641."` nên agent phải transfer sang người. Thất bại do user simulator bịa thông tin, không phải do agent, nên không tính vào lỗi agent; trajectory được flag và simulator cần được kiểm tra. Ca rõ hơn nữa là traj_051: lượt user duy nhất là `"As an AI language model, I don't have personal orders ... ###STOP###"` — PASS giả vì task cancel_refuse không cần write.

## 2. OFAT gap attribution (Gate 2)
| run | harness | simulator | model | trials | passes | pass_1 | delta_passes | delta_pass_1 | attribution |
|---|---|---|---|---|---|---|---|---|---|
| Run 0 (Local) | team | local | team | 100 | 43 | 0.43 |  |  |  |
| Run 1 | ref | local | team | 100 | 67 | 0.67 | 24 | 0.24 | Δ_Harness |
| Run 2 | ref | ref | team | 100 | 74 | 0.74 | 7 | 0.07 | Δ_Simulator |
| Run 3 (Ref) | ref | ref | ref | 100 | 90 | 0.9 | 16 | 0.16 | Δ_Model |
| Gap (Run 3 - Run 0) |  |  |  | 100 |  |  | 47 | 0.47 |  |
| Reference (GV) | ref | ref | ref | 100 | 90 | 0.9 |  |  |  |
| Replication residual (Ref - Run 3) |  |  |  | 100 |  |  | 0 | 0.0 |  |

![waterfall](reports/waterfall_gap.png)

On the same 100 (task, trial) pairs, Run 0 (Local) reaches pass^1 = 0.4300 and Run 3 (Ref) reaches pass^1 = 0.9000, a total gap of +47 passes (+47.0 percentage points). Switching one factor at a time, the gap decomposes exactly into Δ_Harness (Harness) = +24 passes (+24.0 pp, 51.1% of the gap); Δ_Simulator (Simulator) = +7 passes (+7.0 pp, 14.9% of the gap); Δ_Model (Model) = +16 passes (+16.0 pp, 34.0% of the gap). The largest layer is the Harness layer (Δ_Harness = +24 passes, 51.1% of the gap), so fixing the Harness layer is priority #1 for sprint N21. Replication check: our Run 3 scores 90/100 vs the GV reference 90/100 (pass^1 0.9000), a residual of +0 passes (+0.0 pp), so the reference setup is replicated within 5 pp.

## 3. Dev baseline (Gate 3)
Metadata: domain/SHA = `tau2-bench-retail`/`7c1e4b9a2f05`, N = 45, k = 4, n = 4, simulator = `usersim-ref-2026-08-20`, config = {'harness': 'team', 'simulator': 'ref', 'model': 'team'}

| metric | value | 95% CI |
|---|---|---|
| pass^1 | 0.4722 | Wilson [0.4006, 0.545] |
| pass^4 | 0.3333 | bootstrap [0.2, 0.4667] |

pass^j curve: j=1: 0.472, j=2: 0.415, j=3: 0.372, j=4: 0.333

| unit economics | value |
|---|---|
| attempts (incl. retries) / trials / solved | 190 / 180 / 85 |
| target-agent cost, all attempts (USD) | 1.3636 |
| **cost per solved task (USD)** | 0.0160 |
| **latency per solved task (s)** | 25.89 |
| P50 / P95 latency of solved trials (s) | 12.62 / 19.39 |
| eval overhead — user simulator (USD) | 1.0714 |

### 5-bucket failure breakdown
| rank | bucket | count | share | leverage | priority_score |
|---|---|---|---|---|---|
| 1 | Harness / Infra Error | 70 | 0.7368 | 0.9 | 0.6631 |
| 2 | Tool Schema / Arg Error | 9 | 0.0947 | 0.7 | 0.0663 |
| 3 | Policy / Reasoning Violation | 7 | 0.0737 | 0.6 | 0.0442 |
| 4 | Context / State Tracking Loss | 8 | 0.0842 | 0.4 | 0.0337 |
| 5 | Simulator / Ambiguity Breakdown | 1 | 0.0105 | 0.2 | 0.0021 |
| 6 | Other | 0 | 0.0 | 0.0 | 0.0 |

'Other' share = 0.0% (gate: ≤ 15 %). Top-2 for sprint N21: **Harness / Infra Error**, **Tool Schema / Arg Error**.

> TEAM NOTE: for each of the top-2 buckets, describe the concrete fix you will ship in N21 and the metric you expect to move.

**#1 Harness / Infra Error (70/95 lỗi = 73.7 %, leverage 0.9).** 67 ca là rule 5b: harness `team` cắt output của tool ở 545 ký tự (`...[truncated by harness]`), nên `get_user_details`/`get_order_details` mất danh sách order, item_id và `payment_history`; agent không bao giờ thực hiện được write nào. 3 ca còn lại là `infra_error` (tool timeout). Fix cho N21: (1) bỏ giới hạn 545 ký tự, thay bằng một bộ tóm tắt có cấu trúc giữ đủ các trường `order_id`, `status`, `items[].item_id/product_id`, `payment_history`, `payment_methods`; (2) cho phép gọi read tool song song và không fetch lại sau mỗi intent (như harness ref); (3) retry có backoff cho lỗi tool `TimeoutError`/`503`. Metric kỳ vọng: số ca bucket này giảm từ 70 xuống < 15 trên 180 trial; pass^1 dev tăng từ 0.472 lên khoảng 0.65–0.70 (OFAT đo Δ_Harness = +24 pp); pass^4 tăng tương ứng.

**#2 Tool Schema / Arg Error (9/95 = 9.5 %, leverage 0.7).** Write call thiếu tham số bắt buộc, ví dụ `"Error: invalid arguments for modify_pending_order_address: missing 1 required positional argument"` (retail_004, retail_044), `cancel_pending_order` (retail_015, retail_045), `exchange_delivered_order_items` (retail_005), và agent không gọi lại. Fix cho N21: validate tham số theo JSON schema trước khi gửi call; nếu tool trả `Error: invalid arguments`, đưa lỗi vào lại cho model và cho phép tự sửa tối đa 1 lần (recovery loop); bổ sung ví dụ đầy đủ tham số cho 4 write tool trong system prompt. Metric kỳ vọng: số ca bucket này về ≤ 2 trên 180 trial, tỉ lệ write call lỗi schema không được phục hồi về ~0; pass^1 thêm khoảng +4 pp.

## 4. Frozen manifest (Gate 4)
- target model `acme-agent-8b-2026-10-01`, simulator `usersim-ref-2026-08-20`
- system prompt sha256 `d86a2784c728a8b6…`
- protocol k=4, n=4, hard budget cap N21–N23 = **$27.40**
