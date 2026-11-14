# -*- coding: utf-8 -*-
"""Cải thiện 2 graph từ kinh nghiệm bench vòng LOOP (generalizable cho model mới).

Bài học rút ra (từ 6 vòng loop trên 2 target):
L1. QUAN HỆ GIỮA OBJECT (relations) là thứ L2 cần: product→review, user→order,
    user→address/card; repo→issue/PR/release... Graph cũ chỉ có unlocks (node→node)
    nhưng L2 cần object→object-subresource để mở đúng chỗ.
L2. SAMPLE BODY phải là body ĐÃ 2XX THẬT trên bench (không phải guess):
    complaint/address/recycle/privacyRequest 201 — ghi đúng; card/feedback 400/500
    trên version này — ghi body_variants + đánh giá cần chỉnh.
L3. QUIRKS theo version phải ghi lại để lần sau không đốt request vào tường
    đã biết (vd basket PUT 500 mọi biến thể trên phiên bản này).
L4. ALIAS ĐA FORGE/ĐA FRAMEWORK giữ nguyên (404 rẻ, tăng tính tái dụng) —
    đánh dấu alias để instantiate không đếm nhầm là "untried quý giá".
L5. verify_by: target không có Allow (Juice) → khai báo cách verify thay thế
    cho từng node (safe-POST/GET-fallback) để verify.py dùng.
"""
import json
import pathlib

BASE = pathlib.Path(r"apidiscovery\knowledge\domains")

# ---------- ecommerce ----------
p = BASE / "ecommerce.json"
g = json.loads(p.read_text(encoding="utf-8"))
g["relations"] = {
    "product": ["reviews", "prices", "quantity"],
    "user": ["basket", "orders", "addresses", "cards", "payment-methods",
             "recycles", "privacy-requests", "feedbacks", "complaints",
             "security-answers", "wallet"],
    "order": ["tracking", "items", "b2b"],
    "basket": ["items", "coupon", "order"],
    "review": ["author", "product"],
}
g["quirks"] = {
    "basket_put_500": "PUT /rest/basket/{id} trả 500 với MỌI body variant trên "
                      "phiên bản bench (2026-11) — thêm hàng vào giỏ phải qua UI "
                      "hoặc tìm endpoint khác; đừng đốt >2 request",
    "feedback_post_500": "POST /api/Feedbacks 500 với {comment,rating} lẫn "
                         "{comment,rating,UserId} — có thể cần captcha token",
    "card_post_400": "POST /api/Cards cần validate cardNum thật (Luhn?) — "
                     "400 với 16 số giả",
    "no_allow_header": "Target KHÔNG trả Allow trên 405/OPTIONS → "
                       "method_oracle vô dụng; method xác nhận bằng verify_by=safe_probe",
}
fmap = {f["id"]: f for f in g["features"]}
UPD = {
    "complaint.crud": {"sample": {"UserId": 1, "message": "bench", "file": "x.pdf"},
                       "sample_verified": "201 trên bench 2026-11"},
    "address.crud": {"sample": {"fullName": "Bench", "streetAddress": "x", "city": "x",
                                "state": "x", "zipCode": "1", "country": "X",
                                "phoneNumber": "1", "UserId": 1},
                     "sample_verified": "201 trên bench 2026-11"},
    "recycle.crud": {"sample": {"quantity": 1, "address": "x", "isPickup": True, "UserId": 1},
                     "sample_verified": "201 trên bench 2026-11"},
    "privacy.request": {"sample": {"UserId": 1, "type": "export"},
                        "sample_verified": "201 trên bench 2026-11"},
    "card.crud": {"body_variants": [
                      {"fullName": "string", "cardNum": "string 16 số (Luhn?)",
                       "expMonth": "1-12", "expYear": "yyyy", "UserId": "int"}],
                  "quirk": "400 với cardNum giả — cần số thẻ hợp lệ Luhn"},
    "feedback.crud": {"quirk": "500 — có thể cần captcha token từ /rest/captcha"},
    "product.reviews": {"id_sources": {"{pid}": "product.list.response"},
                        "verify_by": "safe_probe"},
    "cart.detail": {"verify_by": "safe_probe"},
    "order.create": {"verify_by": "safe_probe",
                     "quirk": "cần giỏ có hàng — xem basket_put_500"},
}
for fid, upd in UPD.items():
    if fid in fmap:
        fmap[fid].update(upd)
for f in g["features"]:
    f.setdefault("verify_by", "allow_header")     # mặc định; safe_probe cho node khai
p.write_text(json.dumps(g, ensure_ascii=False, indent=1), encoding="utf-8")
print("ecommerce.json: +%d relation, quirk, %d sample verified" % (len(g["relations"]), len(UPD)))

# ---------- cicd ----------
p2 = BASE / "cicd.json"
g2 = json.loads(p2.read_text(encoding="utf-8"))
g2["relations"] = {
    "repo": ["branches", "issues", "pulls", "releases", "tags", "commits",
             "labels", "milestones", "hooks", "keys", "collaborators", "teams",
             "projects", "actions", "topics", "wiki", "contents", "statuses"],
    "org": ["teams", "members", "repos", "hooks", "labels", "projects", "actions"],
    "team": ["members", "repos"],
    "user": ["repos", "orgs", "gpg_keys", "ssh_keys", "tokens", "emails",
             "blocks", "starred", "following", "actions"],
    "issue": ["comments", "labels", "assets", "reactions", "timeline", "subscriptions", "times"],
    "pull": ["reviews", "comments", "files", "commits", "merge"],
    "release": ["assets"],
    "commit": ["statuses", "pull"],
}
g2["quirks"] = {
    "pr_needs_two_branches": "PR cần branch nguồn ≠ đích + commit khác — seed "
                             "branch + commit file trước khi POST pulls",
    "hook_422": "POST hooks thiếu content_type/type → 422; sample đã fix",
    "actions_need_runner": "Cả họ actions/runs/jobs/workflows 404 cho tới khi "
                           "CI runner thật đăng ký + chạy — state-gating tuyệt đối",
    "package_upload": "Package phải upload trước (PUT /api/packages/{owner}/"
                      "generic/{name}/{version}/{file}) mới thấy GET",
    "allow_header_works": "Target có Allow trên 405/OPTIONS → method_oracle "
                          "liệt kê method an toàn (không gọi phá huỷ)",
}
for f in g2["features"]:
    f.setdefault("verify_by", "allow_header")
p2.write_text(json.dumps(g2, ensure_ascii=False, indent=1), encoding="utf-8")
print("cicd.json: +%d relation, quirk" % len(g2["relations"]))
