# CF 优选IP · GitHub 自动抓取版

用 GitHub Actions 每 2 小时自动抓取 CleanIP 的 CF 优选 IP 列表，
存成仓库里的 `三网优选.txt`，内容变了才提交，固定链接永远指向最新版。

数据来源：https://cleanip.io/api/cf-best-ip?format=txt

## 固定下载链接（填进其他软件当订阅/导入地址用）

推荐用这个（GitHub 官方直链，更新最及时）：

```
https://raw.githubusercontent.com/liaowan001/cf-best-ip/main/%E4%B8%89%E7%BD%91%E4%BC%98%E9%80%89.txt
```

备用（jsDelivr CDN，速度快但有缓存，更新可能慢几小时）：

```
https://cdn.jsdelivr.net/gh/liaowan001/cf-best-ip@main/%E4%B8%89%E7%BD%91%E4%BC%98%E9%80%89.txt
```

## 怎么改抓取频率 / 来源网址

打开 `.github/workflows/fetch.yml`：
- 频率：改 `cron:` 那一行（旁边有注释例子）
- 来源网址：改「抓取最新内容」一步里的网址

改完提交，下一轮就按新设置跑。

## 手动立即抓一次

仓库页上方 **Actions** → 左边选「定时抓取 CF 优选IP」→ 右边 **Run workflow** → 绿色按钮。
跑完后仓库首页的提交记录会多一条「更新优选IP …」。

## 注意

- GitHub 的定时不精确：常延迟 10~30 分钟，偶尔跳过一轮，属正常现象。
- 仓库长期完全没动静（约 60 天）时 GitHub 可能暂停定时任务；
  本工作流每次内容变化都会产生提交，一般不会触发；真停了去 Actions 页面点启用即可。
