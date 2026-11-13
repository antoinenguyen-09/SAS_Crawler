"""Route metadata annotations.

Every endpoint decorated with ``api_meta`` gets metadata used to build
``api_map.json`` - the ground-truth "answer key" for measuring how many APIs a
crawler actually discovered:

- roles:   "public" | "any" (any authenticated user) | [list of allowed roles]
- flow:    which business flow the endpoint belongs to
- ui:      True if the endpoint is (directly or via a dynamic URL returned by
           another response) reachable from the frontend UI; False means the
           endpoint is intentionally invisible in the UI (docs / brute-force only).

Contrast fields (dùng để chứng minh project > surface crawler như Katana):

- katana:  True nếu một surface crawler (parse HTML/JS tĩnh) CÓ THỂ tìm thấy
           endpoint này (vì URL xuất hiện literal trong frontend). False nếu
           không — chỉ công cụ biết login đa-role / seed state / chain / đoán mới ra.
           Mặc định = giá trị ``ui`` (literal trong UI thì Katana thường bắt được).
- channel: kênh mà PROJECT này dùng để phát hiện endpoint (khi Katana trượt):
           "xhr_multirole" | "state_chain" | "brute" | "guess_sibling" |
           "version_enum" | "external_edge" | None.
- state:   trạng thái bản ghi bắt buộc để gọi được (precondition). None nếu không gate.
"""


def api_meta(roles=None, flow="general", ui=True, katana=None, channel=None, state=None):
    def deco(fn):
        fn._api_meta = {
            "roles": roles if roles is not None else "any",
            "flow": flow,
            "ui": ui,
            # Mặc định: endpoint có literal trong UI thì Katana tìm được.
            "katana": ui if katana is None else katana,
            "channel": channel,
            "state": state,
        }
        return fn
    return deco
