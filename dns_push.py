#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
把「三网优选.txt」里的 CF 优选 IP 推送到 Cloudflare DNS，做自己的优选域名。

规则：
- 主域名（CF_DNS_NAME）：写入综合延迟最低的 TOP_N 个 IP
- 运营商子域名（可选，PUSH_CARRIER=1 时开启）：在主域名前面加前缀
  yd. = 移动、lt. = 联通、dx. = 电信，各写入该运营商延迟最低的 TOP_CARRIER 个 IP
  （不够数时用「全网」条目补齐）
  例：CF_DNS_NAME=cf.example.com 时自动维护 yd.cf.example.com 等三个子域名
- 所有记录一律「仅 DNS」灰云（proxied=false），TTL 60 秒；
  每次运行都把解析记录对齐成目标集合：多的删、少的加、不对的改
- 缺少任一必填 Secret 时只打印提示并正常退出，不会让工作流报错变红

需要的环境变量（GitHub 仓库 Settings -> Secrets and variables -> Actions）：
  CF_API_TOKEN  Cloudflare API 令牌（权限：区域 DNS 编辑 + 区域读取，只限目标域名所在区域）
  CF_ZONE_ID    域名在 Cloudflare 的区域 ID
  CF_DNS_NAME   优选域名全称，例如 cf.example.com

可选环境变量：
  DATA_FILE    数据文件路径，默认 三网优选.txt
  TOP_N        主域名写入 IP 个数，默认 10
  TOP_CARRIER  每个运营商子域名写入 IP 个数，默认 5
  PUSH_CARRIER 是否维护运营商子域名，默认 1（开），设 0 关闭
  ONLY_CARRIER 只维护某一家运营商时填它的前缀或中文名（lt/yd/dx 或 联通/移动/电信）；
               填了之后：只同步该运营商子域名，主域名和其他运营商子域名的 A 记录会被清空
  DRY_RUN      设 1 时只打印将要写入的 IP，不真的改 DNS（本地自检用）
"""

import json
import os
import re
import sys
import urllib.request
import urllib.error

API_BASE = "https://api.cloudflare.com/client/v4"
CARRIERS = {"移动": "yd", "联通": "lt", "电信": "dx"}


def parse_data_file(path):
    """解析数据文件，返回去重后的条目列表：[{ip, carrier, latency}]，按延迟升序。"""
    entries = []
    seen = set()
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            m = re.match(r"^(\d{1,3}(?:\.\d{1,3}){3}):\d+#", line)
            if not m:
                continue
            ip = m.group(1)
            if ip in seen:
                continue
            seen.add(ip)
            carrier = "全网"
            for name in CARRIERS:
                if name in line:
                    carrier = name
                    break
            lat_m = re.search(r"(\d+)\s*ms", line)
            latency = int(lat_m.group(1)) if lat_m else 99999
            entries.append({"ip": ip, "carrier": carrier, "latency": latency})
    entries.sort(key=lambda e: e["latency"])
    return entries


def pick(entries, n, carrier=None):
    """挑前 n 个 IP。carrier 不为空时优先该运营商，不够用「全网」补齐。"""
    if carrier is None:
        return [e["ip"] for e in entries[:n]]
    chosen = [e["ip"] for e in entries if e["carrier"] == carrier]
    if len(chosen) < n:
        for e in entries:
            if e["carrier"] == "全网" and e["ip"] not in chosen:
                chosen.append(e["ip"])
            if len(chosen) >= n:
                break
    return chosen[:n]


def cf_request(method, url, token, data=None):
    body = json.dumps(data).encode("utf-8") if data is not None else None
    req = urllib.request.Request(url, data=body, method=method)
    req.add_header("Authorization", f"Bearer {token}")
    req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")
        raise RuntimeError(f"Cloudflare API {method} {url} 返回 {e.code}：{detail}") from e


def sync_records(zone_id, token, name, desired_ips, dry_run=False):
    """把 name 的 A 记录集合对齐成 desired_ips（灰云，TTL 60）。"""
    print(f"[{name}] 目标 IP（{len(desired_ips)} 个）：{', '.join(desired_ips)}")
    if dry_run:
        print(f"[{name}] DRY_RUN 模式，跳过实际修改")
        return
    url = f"{API_BASE}/zones/{zone_id}/dns_records?type=A&name={name}&per_page=100"
    result = cf_request("GET", url, token)
    existing = result.get("result", [])
    existing_ips = [r["content"] for r in existing]
    print(f"[{name}] 现有 IP（{len(existing_ips)} 个）：{', '.join(existing_ips) or '无'}")

    for i, ip in enumerate(desired_ips):
        if i < len(existing):
            rec = existing[i]
            if rec["content"] != ip or rec.get("proxied"):
                cf_request("PUT", f"{API_BASE}/zones/{zone_id}/dns_records/{rec['id']}",
                           token, {"type": "A", "name": name, "content": ip,
                                   "proxied": False, "ttl": 60})
                print(f"[{name}] 更新：{rec['content']} -> {ip}")
            else:
                print(f"[{name}] 不变：{ip}")
        else:
            cf_request("POST", f"{API_BASE}/zones/{zone_id}/dns_records",
                       token, {"type": "A", "name": name, "content": ip,
                               "proxied": False, "ttl": 60})
            print(f"[{name}] 新增：{ip}")
    for rec in existing[len(desired_ips):]:
        cf_request("DELETE", f"{API_BASE}/zones/{zone_id}/dns_records/{rec['id']}", token)
        print(f"[{name}] 删除多余：{rec['content']}")


def main():
    token = os.environ.get("CF_API_TOKEN", "").strip()
    zone_id = os.environ.get("CF_ZONE_ID", "").strip()
    dns_name = os.environ.get("CF_DNS_NAME", "").strip()
    data_file = os.environ.get("DATA_FILE", "三网优选.txt")
    top_n = int(os.environ.get("TOP_N", "10"))
    top_carrier = int(os.environ.get("TOP_CARRIER", "5"))
    push_carrier = os.environ.get("PUSH_CARRIER", "1") != "0"
    dry_run = os.environ.get("DRY_RUN") == "1"

    if not os.path.exists(data_file):
        print(f"找不到数据文件 {data_file}，跳过")
        return 0
    entries = parse_data_file(data_file)
    if not entries:
        print("数据文件里没有解析到有效 IP，跳过（不清空现有解析）")
        return 0
    print(f"共解析到 {len(entries)} 个去重 IP")

    # 只维护一家运营商模式：ONLY_CARRIER 可填前缀（lt）或中文名（联通）
    only_raw = os.environ.get("ONLY_CARRIER", "").strip()
    only_carrier = None
    only_prefix = None
    if only_raw:
        for cname, prefix in CARRIERS.items():
            if only_raw in (cname, prefix):
                only_carrier, only_prefix = cname, prefix
        if only_prefix is None:
            print(f"ONLY_CARRIER={only_raw} 不认识（可填 lt/yd/dx 或 联通/移动/电信），按未设置处理")

    base = dns_name or "cf.example.com（示例）"
    targets = []
    cleanups = []
    if only_prefix:
        targets.append((f"{only_prefix}.{base}",
                        pick(entries, top_carrier, only_carrier)))
        cleanups.append(base)
        for prefix in CARRIERS.values():
            if prefix != only_prefix:
                cleanups.append(f"{prefix}.{base}")
    else:
        targets.append((base, pick(entries, top_n)))
        if push_carrier:
            for carrier, prefix in CARRIERS.items():
                targets.append((f"{prefix}.{base}",
                                pick(entries, top_carrier, carrier)))

    if not dry_run and not all([token, zone_id, dns_name]):
        print("还没配置 CF_API_TOKEN / CF_ZONE_ID / CF_DNS_NAME 这三个 Secret，本次只展示计划、不推送。")
        for name, ips in targets:
            print(f"[{name}] 将写入：{', '.join(ips)}")
        for name in cleanups:
            print(f"[{name}] 将清空全部 A 记录")
        return 0

    for name, ips in targets:
        if ips:
            sync_records(zone_id, token, name, ips, dry_run=dry_run)
    for name in cleanups:
        sync_records(zone_id, token, name, [], dry_run=dry_run)
    print("全部完成")
    return 0


if __name__ == "__main__":
    sys.exit(main())
