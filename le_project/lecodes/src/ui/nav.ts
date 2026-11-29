/**
 * Bottom navigation for the three top level screens.
 * Only UIButton has onClick in the le.codes SDK, so every item is a button.
 */
import { palette } from '../theme';

export type Tab = 'lessons' | 'about' | 'translator' | 'dictionary' | 'more';

const TABS: Array<{ id: Tab; label: string }> = [
  { id: 'translator', label: 'Перевод' },
  { id: 'lessons', label: 'Уроки' },
  { id: 'dictionary', label: 'Словарь' },
  { id: 'more', label: 'Ещё' },
];

export function tabBar(active: Tab, screens: Record<string, any>): any {
  return UIColumn(
    UIRow(
      ...TABS.map((tab) =>
        UIButton(
          UIText(tab.label).style({
            fontSize: 11,
            fontWeight: 600,
            color: tab.id === active ? palette.text : palette.textMuted,
          }),
        )
          .style({
            flex: 1,
            height: 42,
            borderRadius: 12,
            bgColor: tab.id === active ? palette.surfaceAlt : 'transparent',
          })
          .onClick(() => {
            if (tab.id !== active) Router.replace(screens[tab.id], { transition: 'fade' });
          })
          .named(`tab-${tab.id}`),
      ),
    ).style({ gap: 6, width: '100%' }),
  )
    .style({
      p: 8,
      pb: 'comfort-bottom',
      bgColor: palette.bg,
      borderTop: `1px solid ${palette.border}`,
    })
    .named('tab-bar');
}
