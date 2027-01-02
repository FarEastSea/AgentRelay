import React, { useEffect, useState } from 'react'

export type ThemeMode = 'system' | 'light' | 'dark'
export type ResolvedTheme = 'light' | 'dark'

const THEME_KEY = 'ar-theme'

function readStoredTheme(): ThemeMode {
  try {
    const v = localStorage.getItem(THEME_KEY)
    if (v === 'light' || v === 'dark' || v === 'system') return v
  } catch {}
  return 'system'
}

export function useTheme() {
  const [mode, setModeState] = useState<ThemeMode>(readStoredTheme)
  const [systemDark, setSystemDark] = useState(() =>
    typeof window !== 'undefined' && matchMedia('(prefers-color-scheme: dark)').matches
  )

  useEffect(() => {
    const mq = matchMedia('(prefers-color-scheme: dark)')
    const onChange = (e: MediaQueryListEvent) => setSystemDark(e.matches)
    mq.addEventListener?.('change', onChange)
    return () => mq.removeEventListener?.('change', onChange)
  }, [])

  const resolved: ResolvedTheme = mode === 'system' ? (systemDark ? 'dark' : 'light') : mode

  useEffect(() => {
    document.documentElement.dataset.theme = resolved
    document.documentElement.dataset.themeMode = mode
  }, [resolved, mode])

  const setMode = (next: ThemeMode) => {
    setModeState(next)
    try {
      localStorage.setItem(THEME_KEY, next)
    } catch {}
  }

  const cycle = () => {
    setMode(mode === 'system' ? 'light' : mode === 'light' ? 'dark' : 'system')
  }

  return { mode, resolved, setMode, cycle }
}

function Svg({ d, size = 15, className = '' }: { d: string; size?: number; className?: string }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.9"
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
      aria-hidden="true"
    >
      <path d={d} />
    </svg>
  )
}

export const Icon = {
  Sun: () => (
    <Svg d="M12 3v2m0 14v2M4.9 4.9l1.4 1.4m11.4 11.4l1.4 1.4M3 12h2m14 0h2M4.9 19.1l1.4-1.4m11.4-11.4l1.4-1.4M16 12a4 4 0 1 1-8 0 4 4 0 0 1 8 0Z" />
  ),
  Moon: () => <Svg d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8Z" />,
  Auto: () => <Svg d="M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18Zm0 0v18" />,
  Cube: () => <Svg d="M12 2 3 7v10l9 5 9-5V7l-9-5Zm0 0v10m0 10V12m0 0L3 7m9 5 9-5" />,
  Users: () => <Svg d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8Zm13 10v-2a4 4 0 0 0-3-3.9M16 3.1a4 4 0 0 1 0 7.8" />,
  Panel: () => <Svg d="M4 5h16v14H4V5Zm10 0v14" />,
  Close: () => <Svg d="M18 6 6 18M6 6l12 12" />,
  Refresh: () => <Svg d="M21 12a9 9 0 1 1-2.6-6.4L21 8m0-5v5h-5" />,
  Trash: () => <Svg d="M3 6h18M8 6V4h8v2m-9 0 1 14h8l1-14" />,
  Download: () => <Svg d="M12 3v12m0 0-4-4m4 4 4-4M4 19h16" />,
  Spark: () => <Svg d="m12 3 2 5.5L20 10l-4.5 3.5L17 20l-5-3-5 3 1.5-6.5L4 10l6-1.5L12 3Z" />,
  Chat: () => <Svg size={14} d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2Z" />,
  Folder: () => <Svg size={14} d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2Z" />,
  Doc: () => <Svg size={14} d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8Zm0 0v6h6M8 13h8M8 17h6" />,
  Clip: () => <Svg size={14} d="m21.44 11.05-9.19 9.19a6 6 0 0 1-8.49-8.49l9.19-9.19a4 4 0 0 1 5.66 5.66l-9.2 9.19a2 2 0 0 1-2.83-2.83l8.49-8.48" />,
  Image: () => <Svg size={14} d="M5 3h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2Zm4 6a1.5 1.5 0 1 0 0-3 1.5 1.5 0 0 0 0 3Zm12 8-5-5-4 4-2-2-5 5" />,
}

export function ThemeToggle({ mode, onCycle }: { mode: ThemeMode; onCycle: () => void }) {
  const label = mode === 'system' ? '自动' : mode === 'light' ? '浅色' : '深色'
  return (
    <button
      type="button"
      className="pill-btn icon-btn"
      onClick={onCycle}
      title={`主题：${label}（点击切换）`}
      aria-label={`切换主题，当前${label}`}
    >
      {mode === 'system' ? <Icon.Auto /> : mode === 'light' ? <Icon.Sun /> : <Icon.Moon />}
      <span className="pill-label">{label}</span>
    </button>
  )
}

export function formatBytes(bytes: number) {
  if (!Number.isFinite(bytes) || bytes < 1024) return `${Math.max(0, Math.round(bytes || 0))} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  if (bytes < 1024 * 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
  return `${(bytes / (1024 * 1024 * 1024)).toFixed(2)} GB`
}

export type UpdateInfo = {
  version: string
  channel: string
  build?: string
  mode: string
  update_supported: boolean
  feed_configured: boolean
  reason: string
  checked_at?: number | null
  latest?: string | null
  available: boolean
  notes?: string
  download_url?: string
  sha256?: string
  size?: number
}

export type StorageReport = {
  data_dir: string
  db_bytes: number
  wal_bytes: number
  cache_bytes: number
  cache_files: number
  worlds_bytes: number
  update_bytes: number
  temp_bytes: number
  temp_items: number
  expired_uploads: number
  cancelled_blocks: number
  total_bytes: number
}

export function SystemModal({
  open,
  onClose,
  api,
  updateInfo,
  setUpdateInfo,
  initialTab = 'update',
}: {
  open: boolean
  onClose: () => void
  api: (path: string, body?: unknown) => Promise<any>
  updateInfo: UpdateInfo | null
  setUpdateInfo: (info: UpdateInfo) => void
  initialTab?: 'update' | 'storage'
}) {
  const [tab, setTab] = useState<'update' | 'storage'>(initialTab)
  const [feed, setFeed] = useState('')
  const [storage, setStorage] = useState<StorageReport | null>(null)
  const [busy, setBusy] = useState(false)
  const [busyKind, setBusyKind] = useState<'' | 'check' | 'download' | 'cleanup'>('')
  const [dlState, setDlState] = useState<{ status: string; downloaded: number; total: number; percent: number; speed_bps?: number; path?: string; channel?: string; error?: string } | null>(null)
  const [channel, setChannel] = useState('auto')
  const [customPrefix, setCustomPrefix] = useState('')
  const [channels, setChannels] = useState<Array<{ id: string; label: string }>>([
    { id: 'auto', label: '自动测速（按实测网速）' },
    { id: 'github', label: 'GitHub 直连 / 系统代理' },
    { id: 'gh_proxy', label: 'gh-proxy.com 加速' },
    { id: 'edgeone_ghproxy', label: 'edgeone.gh-proxy.com 加速' },
    { id: 'hk_ghproxy', label: 'hk.gh-proxy.com 加速' },
    { id: 'ghproxy_net', label: 'ghproxy.net 加速' },
  ])
  const [msg, setMsg] = useState('')
  const [downloadedPath, setDownloadedPath] = useState('')
  const [vacuum, setVacuum] = useState(false)
  const isTauri = typeof window !== 'undefined' && '__TAURI_INTERNALS__' in window

  useEffect(() => {
    if (!open) return
    setTab(initialTab)
    setMsg('')
    api('update/status').then(setUpdateInfo).catch(() => {})
    api('update/channels').then((d) => { if (d?.channels?.length) setChannels(d.channels) }).catch(() => {})
    api('update/progress').then((p) => {
      if (!p) return
      if (p.status === 'downloading') {
        setDlState(p)
        setBusy(true)
        setBusyKind('download')
      } else if (p.status === 'done' && p.path) {
        setDlState(p)
        setDownloadedPath(p.path)
      }
    }).catch(() => {})
    api('storage').then(setStorage).catch(() => {})
  }, [open, initialTab])

  useEffect(() => {
    if (!open || dlState?.status !== 'downloading') return
    let active = true
    const timer = window.setInterval(async () => {
      try {
        const p = await api('update/progress')
        if (!active || !p) return
        setDlState(p)
        if (p.status === 'done') {
          setBusy(false)
          setBusyKind('')
          setDownloadedPath(p.path || '')
          setMsg(
            isTauri
              ? `已校验并下载到：${p.path}。点击「立即安装并重启」即可完成升级。`
              : `已校验并下载到：${p.path}。请退出当前应用后运行安装器完成升级。`
          )
        } else if (p.status === 'cancelled') {
          setBusy(false)
          setBusyKind('')
          setMsg('已取消下载，未保留临时文件。')
        } else if (p.status === 'error') {
          setBusy(false)
          setBusyKind('')
          setMsg(`下载失败：${p.error || '未知错误'}`)
        }
      } catch {
        // Keep polling transiently while downloading.
      }
    }, 400)
    return () => { active = false; window.clearInterval(timer) }
  }, [open, dlState?.status])

  if (!open) return null

  const runCheck = async () => {
    setBusy(true)
    setBusyKind('check')
    setMsg('')
    try {
      const next = await api('update/check', { feed_url: feed.trim() })
      setUpdateInfo(next)
      setMsg(next.available ? `发现新版本 ${next.latest}` : next.reason || '当前已是最新版本')
    } catch (e) {
      setMsg(`检查失败：${String(e)}`)
    } finally {
      setBusy(false)
      setBusyKind('')
    }
  }

  const runDownload = async () => {
    if (!updateInfo?.download_url || !updateInfo.sha256) return
    setBusy(true)
    setBusyKind('download')
    setDownloadedPath('')
    setMsg('')
    try {
      const res = await api('update/download', {
        url: updateInfo.download_url,
        sha256: updateInfo.sha256,
        size: updateInfo.size || 0,
        background: true,
        channel,
        custom_prefix: customPrefix.trim(),
      })
      if (res?.status === 'downloading') {
        setDlState(res)
      } else if (res?.path) {
        setDownloadedPath(res.path)
        setDlState({ status: 'done', downloaded: res.size || 0, total: res.size || 0, percent: 100, path: res.path })
        setBusy(false)
        setBusyKind('')
      }
    } catch (e) {
      setMsg(`下载失败：${String(e)}`)
      setBusy(false)
      setBusyKind('')
    }
  }

  const runCancelDownload = async () => {
    try {
      const p = await api('update/cancel', {})
      setDlState(p)
      setBusy(false)
      setBusyKind('')
      setMsg('已取消下载，未保留临时文件。')
    } catch (e) {
      setMsg(`取消失败：${String(e)}`)
    }
  }

  const runInstallAndQuit = async () => {
    if (!downloadedPath) return
    setBusy(true)
    try {
      const invoke = (window as any).__TAURI_INTERNALS__?.invoke
      if (typeof invoke !== 'function') throw new Error('当前环境不支持自动拉起安装器')
      await invoke('launch_installer_and_quit', { path: downloadedPath })
    } catch (e) {
      setMsg(`启动安装器失败：${String(e)}`)
      setBusy(false)
    }
  }

  const runCleanup = async () => {
    setBusy(true)
    setMsg('')
    try {
      const res = await api('storage/cleanup', {
        clear_caches: true,
        clear_temp: true,
        clear_updates: true,
        prune_cancelled_blocks: true,
        vacuum,
      })
      setStorage(res.report)
      setMsg(
        res.actions?.length
          ? `清理完成：${res.actions.join('、')}（释放 ${formatBytes(res.freed_bytes)}）`
          : `当前很干净，无可清理冗余（释放 ${formatBytes(res.freed_bytes)}）`
      )
    } catch (e) {
      setMsg(`清理失败：${String(e)}`)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-label="版本更新与空间管理" onClick={onClose}>
      <div className="modal-card" onClick={(e) => e.stopPropagation()}>
        <div className="modal-head">
          <div>
            <strong>版本更新与空间管理</strong>
            <small>
              {updateInfo ? `v${updateInfo.version} · ${updateInfo.mode === 'docker' ? '容器部署' : updateInfo.mode === 'desktop' ? 'Windows 桌面端' : 'Web 服务'}` : '读取中…'}
            </small>
          </div>
          <button type="button" className="icon-only" onClick={onClose} aria-label="关闭窗口">
            <Icon.Close />
          </button>
        </div>

        <div className="segmented">
          <button type="button" className={tab === 'update' ? 'on' : ''} onClick={() => setTab('update')}>
            <Icon.Refresh /> 软件更新
          </button>
          <button type="button" className={tab === 'storage' ? 'on' : ''} onClick={() => setTab('storage')}>
            <Icon.Trash /> 空间清理
          </button>
        </div>

        {tab === 'update' ? (
          <div className="modal-body">
            {updateInfo && !updateInfo.update_supported ? (
              <div className="notice-box">
                <p>{updateInfo.reason}</p>
                <small>容器与 NAS 环境请继续使用镜像标签/Compose 更新，不会在软件内下载可执行文件。</small>
              </div>
            ) : (
              <>
                <div className="field-group">
                  <label>更新清单地址（可选，HTTPS 或本机回环）</label>
                  <input
                    value={feed}
                    onChange={(e) => setFeed(e.target.value)}
                    placeholder="留空则使用默认 GitHub Releases 更新源"
                  />
                </div>
                {updateInfo?.available && updateInfo.mode === 'desktop' && updateInfo.download_url && (
                  <div className="field-group">
                    <label>下载加速渠道（手动指定不回退，仍强制校验官方 SHA-256）</label>
                    <select value={channel} disabled={busy} onChange={(e) => setChannel(e.target.value)}>
                      {channels.map((ch) => (
                        <option key={ch.id} value={ch.id}>{ch.label}</option>
                      ))}
                    </select>
                    <input
                      style={{ marginTop: 6 }}
                      value={customPrefix}
                      disabled={busy}
                      onChange={(e) => setCustomPrefix(e.target.value)}
                      placeholder="可选：自定义 HTTPS 加速前缀（留空使用所选渠道）"
                    />
                  </div>
                )}
                <div className="modal-actions">
                  <button type="button" className="primary-btn" disabled={busy} onClick={runCheck}>
                    <Icon.Refresh /> {busyKind === 'check' ? '检查中…' : '检查更新'}
                  </button>
                  {updateInfo?.available && updateInfo.mode === 'desktop' && updateInfo.download_url && dlState?.status !== 'downloading' && (
                    <button type="button" className="primary-btn" disabled={busy} onClick={runDownload}>
                      <Icon.Download /> 下载并校验安装器
                    </button>
                  )}
                  {dlState?.status === 'downloading' && (
                    <button type="button" onClick={runCancelDownload}>
                      取消下载
                    </button>
                  )}
                  {isTauri && downloadedPath && dlState?.status !== 'downloading' && (
                    <button type="button" className="primary-btn" disabled={busy} onClick={runInstallAndQuit}>
                      立即安装并重启
                    </button>
                  )}
                </div>
                {dlState?.status === 'downloading' && (
                  <div className="progress-wrap">
                    <div className="progress-track">
                      <div className="progress-fill" style={{ width: `${Math.max(2, dlState.percent)}%` }} />
                    </div>
                    <small className="progress-meta">
                      {dlState.channel ? `渠道：${dlState.channel} · ` : ''}正在下载 {dlState.percent}% · {formatBytes(dlState.downloaded)}
                      {dlState.total > 0 ? ` / ${formatBytes(dlState.total)}` : ''}
                      {dlState.speed_bps ? ` · ${formatBytes(dlState.speed_bps)}/s` : ''}
                    </small>
                  </div>
                )}
                {updateInfo?.available && (
                  <div className="notice-box accent-box">
                    <strong>发现新版本 v{String(updateInfo.latest || '').replace(/^v/i, '')}</strong>
                    {updateInfo.notes && (
                      <p className="modal-notes">
                        {updateInfo.notes
                          .replace(/\r/g, '')
                          .replace(/^###\s+/gm, '')
                          .replace(/\n*---\n[\s\S]*$/, '')
                          .trim()}
                      </p>
                    )}
                    {updateInfo.sha256 && <small className="mono">SHA-256: {updateInfo.sha256.slice(0, 20)}…</small>}
                  </div>
                )}
              </>
            )}
          </div>
        ) : (
          <div className="modal-body">
            {storage ? (
              <>
                <div className="stat-grid">
                  <div className="stat-item"><span>总占用</span><b>{formatBytes(storage.total_bytes)}</b></div>
                  <div className="stat-item"><span>主数据库</span><b>{formatBytes(storage.db_bytes)}</b></div>
                  <div className="stat-item"><span>WAL 日志</span><b>{formatBytes(storage.wal_bytes)}</b></div>
                  <div className="stat-item"><span>传输缓存</span><b>{formatBytes(storage.cache_bytes)}</b></div>
                  <div className="stat-item"><span>已下载更新包</span><b>{formatBytes(storage.update_bytes)}</b></div>
                  <div className="stat-item"><span>陈旧临时文件</span><b>{formatBytes(storage.temp_bytes)}</b></div>
                </div>
                <small>
                  过期上传分片 {storage.expired_uploads} 条 · 已取消任务源码块 {storage.cancelled_blocks} 条 · 世界记录与项目源码不会被删除
                </small>
                <label className="check-row">
                  <input type="checkbox" checked={vacuum} onChange={(e) => setVacuum(e.target.checked)} />
                  同时执行数据库 VACUUM 压缩（大型库可能耗时数秒）
                </label>
                {updateInfo?.available && updateInfo.mode === 'desktop' && updateInfo.download_url && (
                  <div className="field-group">
                    <label>下载加速渠道（仍强制校验官方 SHA-256）</label>
                    <select value={channel} disabled={busy} onChange={(e) => setChannel(e.target.value)}>
                      {channels.map((ch) => (
                        <option key={ch.id} value={ch.id}>{ch.label}</option>
                      ))}
                    </select>
                  </div>
                )}
                <div className="modal-actions">
                  <button type="button" className="primary-btn" disabled={busy} onClick={runCleanup}>
                    <Icon.Trash /> {busy ? '清理中…' : '一键安全清理'}
                  </button>
                  <button type="button" disabled={busy} onClick={() => api('storage').then(setStorage)}>
                    刷新统计
                  </button>
                </div>
              </>
            ) : (
              <p>正在统计空间占用…</p>
            )}
          </div>
        )}

        {msg && <div className="modal-status">{msg}</div>}
      </div>
    </div>
  )
}
