# ifind-finance-data SKILL 1.6.0 安装报告

- 安装时间：2026-12-24 23:25~23:50（Asia/Shanghai）
- 官方指南：https://mcp.51ifind.com/gwstatic/static/ds_web/ifind-mcp-web/skills/SKILL_INSTALL_GUIDE.md
- 官方安装包：https://s.thsi.cn/cd/ifind-java-ds-bff-web-container/ifind-mcp-web/skills/ifind-finance-data-1.6.0.zip
- ZIP 大小：41,716 bytes；SHA-256：`b22e1f2e086c8655d102e214463fe250b7a48fb61bc0238a751e186fcca5aa85`；zipfile.testzip：OK

## 安装路径

- 最终安装目录：`C:\Users\76731\.trae-cn\skills\ifind-finance-data`
- 说明：任务指定的 `C:\Users\76731\.trae\skills\` 在本机不存在；Trae CN 实际技能根目录为 `C:\Users\76731\.trae-cn\skills\`（已安装 engineering-bid-writer / gh-cli / git-commit / 旧版 ifind-finance-data）。经用户确认后覆盖该目录下旧版 v1.5.0。
- 旧版备份：`C:\Users\76731\AppData\Local\Temp\ifind_skill_backup_v150_20261224`（17 个文件，仅用于回滚，含旧密钥，未放入证据包）

## 版本

- SKILL.md frontmatter：`name: ifind-finance-data`，`version: "1.6.0"`，`author: iFinD`
- 目录结构（1.6.0 官方包为子目录结构，与安装指南文字描述略有差异，按 ZIP 实际内容安装）：
  - `SKILL.md`（14,365 bytes）
  - `README.md`（1,556 bytes）
  - `scripts/call-node.js`（8,504 bytes，零依赖）
  - `scripts/call.py`（6,222 bytes，需 requests）
  - `config/mcp_config.json`（auth_token）
  - `config/skill_env_config.json`（agent_name）
  - `references/`：17 个 .md 文档（bond, cn_stock, edb, enterprise, fund, future, global_stock, help, index, law, market_statistics, news_notices, quotes, security_market, security_sections, version, watchlist）

## 运行环境

- Windows 10.0.26300.10253
- Node.js v24.19.0（npm 11.17.0）— `node --check scripts/call-node.js` 通过
- Python 3.14.7 — `python -m py_compile scripts/call.py` 通过（pycache 已清理）
- 端点可达性：`https://api-mcp.51ifind.com:8643/ds-mcp-servers/hexin-ifind-ds-stock-mcp` GET 返回 405（0.19s，说明服务可达，需 POST JSON-RPC）

## 文件完整性

- ZIP `testzip()` 返回 None（无损坏成员），共 23 个文件成员
- 安装后目录与 ZIP 解压内容逐文件 SHA-256 比对：21 个文件完全一致（仅 `config/mcp_config.json` 与 `config/skill_env_config.json` 按流程写入）；无缺失、无多余文件
- 详见 `evidence/install_manifest.json`、`evidence/environment_check.json`

## API Key 配置状态（脱敏）

- 来源：旧版 v1.5.0 的 `mcp_config.json` 中已有非占位 auth_token（930 字符），按用户选择保留并迁入新版 `config/mcp_config.json`
- 占位符检测：False；首尾空白：无
- 脱敏显示：`***feYg`；SHA-256 前 12 位：`badeb3c4263c`
- `config/skill_env_config.json`：`{"agent_name": "trae"}`
- 未向日志/报告输出完整密钥；未改动任何 TRAE 插件/MCP 配置（`plugin-config.json`、`installed-plugins.json`、`skill-config.json` mtime 均早于本次安装，未触碰）

## 自检结果

- 方法：按官方指南第 6 步生成临时脚本 `$TEMP/__skill_selfcheck.js`，require `.../scripts/call-node.js` 并调用 `listTools("stock")`
- 结果：`SELFCHECK_RESULT: {"ok":true,"status_code":200, ... "tools":[get_stock_summary, search_stocks, ...]}` → **通过**
- 另对全部 13 个 server_type 调用 `listTools`：均 HTTP 200、ok=true，共 67 个工具
- 通过 help server `get_help_info` 实际 `call()` 3 次（search / get_account_entitlements / get_account_quota_balance）及 get_product_users_entitlements 1 次：均 ok=true, HTTP 200，证明 call() 通信与鉴权可用

## 工具清单（listTools 实测，共 67 个）

- stock（11）：get_stock_summary, search_stocks, get_stock_performance, get_stock_info, get_stock_shareholders, get_stock_financials, get_risk_indicators, get_stock_events, get_esg_data, stock_highfreq_quotes, get_stock_sections
- fund（9）：search_funds, get_fund_profile, get_fund_market_performance, get_fund_ownership, get_fund_portfolio, get_fund_financials, get_fund_company_info, fund_highfreq_quotes, get_fund_sections
- edb（2）：get_edb_data, search_edb
- news（4）：search_notice, search_news, search_trending_news, search_special_text
- bond（5）：bond_basic_info, bond_market_data, bond_financial_data, bond_special_data, bond_highfreq_quotes
- global_stock（5）：search_global_stocks, global_stock_profile, global_stock_quotes, global_stock_financial, global_stock_events
- index（3）：index_data, sector_data, index_highfreq_quotes
- future（2）：future_profile, future_quotes
- enterprise（2）：kuaicha_tool_discover, kuaicha_tool_call
- law（6）：case_search, case_browser, legal_article_search, law_content_visit, legal_practical_search, webpage_visit
- market（14）：get_stock_summary, fetch_edb, search_edb, search_notice, search_news, search_trending_news, security_highfreq_quotes, get_security_indicators, search_securities, market_statistics, security_market_judge, get_security_sections, get_help_info, search_special_text
- selfstock（3）：get_watchlist, get_watchlist_data, update_watchlist
- help（1）：get_help_info

## 账号权限（实测 get_account_entitlements / quota）

- 权益类型：个人基础版
- 月度 MCP 通用请求上限 3,000 次；通用 QPS 5；当月剩余 4,647 次（服务端返回原文）
- 快查旗下每个工具 50 次/月；法智旗下每个工具 50 次/月；EDB 指标搜索 20 次/月；CSV 下载 5 次/月（单次 2,000 单元格）
- 智能证券筛选类（search_securities 等）、market_statistics：不限
- 额度刷新预计：2027-01-01 00:00（北京时间）

## 尚未开放的权限

- 高频实时行情独立限流池：不支持（仅个人专业版/旗舰版提供 5 次/秒独立池；基础版高频行情工具共用通用 QPS）
- 快查/法智较高额度（专业版 1,000/100 次每工具、旗舰版 2,000/200 次每工具）未开放
- EDB 搜索更高额度（专业版 200 次/月、旗舰版 500 次/月）未开放
- CSV 下载更高额度（专业版 100 次/月、旗舰版 300 次/月）及更大单元格上限（6,000/12,000）未开放
- 月通用请求量 8,000 / 20,000 次两档未开放
- 注：67 个工具在 tools/list 层面均可见可列，未发现 403/401；权限差异体现在额度与高频限流池上，非工具不可见

## 临时脚本清理

- 已删除：`__skill_selfcheck.js`、`__skill_alltools.js`、`__skill_entitlements.js`、`__skill_prodentitle.js`、`ifind_verify_files.py`、`ifind_extract_160`、`scripts/__pycache__`
- 保留：官方 ZIP、旧版备份（见上）

## Trae 识别情况

- 安装目录与 SKILL.md frontmatter 合法，位于 Trae CN 实际 skills 目录
- 当前会话启动时加载的技能快照中未见独立 `ifind-finance-data` 条目，仅见插件版 `trae-remote-official:ifind:ifind-finance-data`（1.5.1，未触碰）
- 结论：**需要重启 Trae 或重新加载窗口/Skills 后才能识别独立技能**；重启后可在技能列表确认 `ifind-finance-data` v1.6.0

## 安全边界确认

- 未修改致富经生产数据库、未修改现有趋势算法
- 未覆盖其他 Skills（engineering-bid-writer / gh-cli / git-commit 保持原样）
- 未泄露 API Key，未使用占位符密钥发起请求，未伪造测试结果
