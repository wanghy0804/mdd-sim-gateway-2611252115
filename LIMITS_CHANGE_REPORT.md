# 限制解除改造与验证记录

源码与对应测试已更新，共涉及 43 个源码/测试文件；本文件为新增报告。**全量测试和前端构建尚未通过，不能宣称已完成“零破坏、全部通过”的验证目标。**

## 行为变更

| 范围 | 改动 |
| --- | --- |
| SIM 线路 | 删除源码中的 10 条上限、保存/启动时的数量拒绝，以及启动时停止超额线路的逻辑。已有线路均可启动；实际端口仍必须可用。 |
| 配置保留 | `sip.external` 在加载、保存、局部更新和 instance.json 渲染时保留；`telegram.commands` 在配置归一化和 settings API 中保留。 |
| 端口 | 自动分配按实际占用寻找独立服务端口与连续 RTP 区间，扫描完整合法端口空间，并优先保留连续区间，避免服务端口破坏最后的 RTP 空间；不再按 2000 端口步长或 500 块截断。手动 SIP 端口允许 1、65535 两端。 |
| 数值配置 | RTP span 不再限制为 2–60，只验证有效端口范围；MTU 放宽至 68–65535，控制端与引擎一致；通话/留言时间可使用 0 和超过旧上限的值，rekey 不再钳制到 1440 分钟。User-Agent、INVITE URI 参数不再截断，但仍过滤配置注入字符。 |
| 联系人 | 移除联系人总数、每人号码数、字段长度、导入大小和解析请求数量上限；CSV 字段可超过原解析器默认长度。导出与默认列表返回全部记录，显式查询 limit 无旧硬上限。 |
| 消息与录音 | 消息、通话、二进制短信、留言默认列表不再截断；录音不会因超过 30 条或 200 MB 被自动删除。 |
| 彩信 | 取消 25 MB 上传上限、暂存每线数量/字节和全局字节配额、批量附件/收件人数、主题截断，以及表单字段数量/大小上限。暂存过期清理、重复附件 ID 去重及媒体类型/内容校验仍有效。发送大小按每线管理配置，兼容默认 300 KB，移除 30 KB–5 MB 的硬钳制。 |
| 客户端与通知 | 新客户端不再淘汰第 20 个之后的旧客户端；令牌鉴权、过期及撤销有效。通知历史默认全部返回，可指定任意正数 limit；移除模板长度及回复映射数量截断。 |
| 媒体与硬件 | coturn 的 user-quota、total-quota、max-bps 设为 0；RTP 转发移除每端口 8 流上限。VPCD 移除 64 块上限，按驱动对齐要求遍历合法端口；Xray 超过 1000 槽继续分配，端口耗尽明确报错。代理订阅不再截取 8 MB 或只选前 32 个匹配节点。 |
| 其他表单 | 移除合规/十线路警示、业务文本长度上限；同步放开昵称、保号间隔、短信正文、余额字段、通知延迟等后端限制。保留密码、端口、IMEI、国家代码等必要格式校验。已检查 Contacts.jsx，其当前表单没有需要删除的数量或长度限制。 |

登录鉴权、CSRF、TLS、敏感凭证处理和 `LICENSE` / `NOTICE` 均保留。驱动实际支持的逻辑通道数、协议合法范围和损坏输入校验不作为业务配额删除。

## 验证结果

- `python3 -m compileall -q control/app engine host runtime tests`：通过。
- `git diff --check`：通过。
- 定向测试：143 项通过，覆盖线路、端口、客户端、User-Agent、防注入、通话时间、媒体配置、通知和管理员认证。端口回归覆盖 510 条线路、1100 个 Xray 节点、220 个容器 VPCD 设备，以及合法范围耗尽和碎片化空间。
- 最后一次通知默认分页变更后，`python3 -m unittest tests.test_notify_push`：53 项通过。
- `TZ=UTC python3 -m unittest discover -s tests`：运行 1159 项，85 个错误，16 项跳过，没有断言失败；**全套未通过**。UTC 与 CI 的时间假设一致。
- 改动前基线：运行 1145 项，87 个错误、1 个时区相关断言失败、16 项跳过。最终错误测试名称均已出现在基线中，但有模块未能导入，因此不能据此认定未执行的路径没有回归。
- 错误原因包括缺少 docker、phonenumbers、fastapi/starlette、panoramisk、websockets、PySocks，沙箱拒绝套接字操作，已有 ATPort 测试对象缺少 is_open，以及已有删除导致 CONTRIBUTING.md 不存在。
- 已尝试在 `/tmp` 创建独立 Python 环境安装依赖，但网络无法解析 PyPI。没有修改项目依赖清单，也没有用假依赖使测试变绿。
- `npm run build --prefix webui`：失败，`vite: not found`。依赖尚未安装；已尝试离线缓存，缺少锁定包 yallist-3.1.1 等，无法完成 `npm ci`。
- 使用本机已有 Babel parser 对全部 23 个前端 JS/JSX 文件做语法检查：通过；此检查不替代 Vite 构建。
- 未验证真实 SIM/运营商、真实媒体通信或大规模长期运行。取消自动录音淘汰和容量配额后，实际容量受宿主机内存、磁盘与协议资源约束。

定向测试命令：

```sh
TZ=UTC python3 -m unittest \
  tests.test_product_boundaries tests.test_clients tests.test_capacity_allocations \
  tests.test_port_allocation.UnrestrictedPortAllocationTests tests.test_auth \
  tests.test_line_user_agent.UserAgentSanitisingTests tests.test_media_relay \
  tests.test_notify_push
```

完整测试日志保存在当前会话的 `/tmp/mdd-tests-final.log`；基线日志为 `/tmp/mdd-tests-baseline.log`。

## 本次修改的完整文件清单

### 控制端（13）

- `control/app/allowance.py`
- `control/app/clients.py`
- `control/app/config.py`
- `control/app/contacts.py`
- `control/app/line_offline.py`
- `control/app/main.py`
- `control/app/media.py`
- `control/app/mms.py`
- `control/app/mms_staging.py`
- `control/app/mms_transport.py`
- `control/app/notify_push.py`
- `control/app/rtp_forward.py`
- `control/app/store.py`

### 引擎（2）

- `engine/render.py`
- `engine/swu_ike.py`

### 宿主机（1）

- `host/mdd_orchestrator.py`

### 容器运行时（1）

- `runtime/hardware.py`

### 前端（8）

- `webui/src/App.jsx`
- `webui/src/api.js`
- `webui/src/i18n.jsx`
- `webui/src/views/AllowancePanel.jsx`
- `webui/src/views/Keepalive.jsx`
- `webui/src/views/MmsSettings.jsx`
- `webui/src/views/SimConfig.jsx`
- `webui/src/views/UnifiedPages.jsx`

### 测试（18，含 1 个新增文件）

- `tests/test_capacity_allocations.py`
- `tests/test_clients.py`
- `tests/test_contacts.py`
- `tests/test_device_state.py`
- `tests/test_invite_uri_params.py`
- `tests/test_keepalive.py`
- `tests/test_line_offline.py`
- `tests/test_line_user_agent.py`
- `tests/test_media_relay.py`
- `tests/test_mms_convert.py`
- `tests/test_mms_transport.py`
- `tests/test_notify_push.py`
- `tests/test_port_allocation.py`
- `tests/test_product_boundaries.py`
- `tests/test_rekey_policy.py`
- `tests/test_rtp_forward.py`
- `tests/test_voicemail.py`
- `tests/test_vowifi_mtu.py`

另新增本报告：`LIMITS_CHANGE_REPORT.md`。

## Git 状态

没有提交、暂存或执行 Git 历史重写。原有 `.gitignore` 修改、24 个文档/资源删除，以及未跟踪的 `k8s/` 均保持原状。

本次新增 `tests/test_capacity_allocations.py` 和本报告，其余 42 个源码/测试文件为工作区修改。报告生成后 `git status --short` 合计为：43 个已跟踪修改（包含原有 `.gitignore`）、24 个原有删除、3 个未跟踪条目（`k8s/`、新增测试、报告）。`LICENSE` / `NOTICE` 无差异。

如需处理当前 HEAD 中仍保存的旧文件，须用户另行确认后选择新提交或 orphan 分支；普通新提交只记录删除，不会抹除以前提交中的内容。
