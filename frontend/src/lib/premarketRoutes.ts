/**
 * 盘前区域路由与入口（ZFJ-PREMARKET-AUCTION-MIGRATION-R1）。
 *
 * 原「盘前」入口由两个并列入口替换：竞价异动 / 竞价承接。
 * `/premarket` 旧链接保留并重定向到竞价异动（书签 / 刷新 / 前进后退兼容）。
 */
export const PREMARKET_LEGACY_PATH = '/premarket'
export const PREMARKET_MOVERS_PATH = '/premarket/auction-movers'
export const PREMARKET_ACCEPTANCE_PATH = '/premarket/auction-acceptance'

export const PREMARKET_TABS = [
  { to: PREMARKET_MOVERS_PATH, label: '竞价异动' },
  { to: PREMARKET_ACCEPTANCE_PATH, label: '竞价承接' },
] as const
