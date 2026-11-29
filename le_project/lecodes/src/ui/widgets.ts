/**
 * Shared UI pieces: headings, cards, chips, the "was / became" comparison.
 */
import { card, colors, palette, smallText } from '../theme';

type TextSource = string | (() => string);

export function heading(title: string, subtitle?: string): any {
  return UIColumn(
    UIText(title).style({ fontSize: 26, fontWeight: 700, color: palette.text }),
    subtitle ? UIText(subtitle).style({ ...smallText, fontSize: 14 }) : null,
  ).style({ gap: 4 });
}

export function sectionTitle(text: string): any {
  return UIText(text).style({
    fontSize: 12,
    fontWeight: 700,
    letterSpacing: 0.6,
    color: palette.textMuted,
  });
}

export function cardBox(...children: any[]): any {
  return UIColumn(...children).style(card);
}

export function chip(label: string, onTap: () => void, active?: () => boolean): any {
  return UIButton(UIText(label).style({ fontSize: 13, color: palette.text }))
    .style({
      height: 34,
      px: 12,
      borderRadius: 17,
      bgColor: palette.surfaceAlt,
      border: `1px solid ${palette.border}`,
      $active: { bgColor: colors.accent, borderColor: colors.accent },
    })
    .class({ active: active ?? (() => false) })
    .onClick(onTap);
}

export function primaryButton(label: string, onTap: () => void): any {
  return UIButton(UIText(label).style({ fontSize: 15, fontWeight: 700, color: 'white' }))
    .style({
      height: 48,
      borderRadius: 12,
      bgColor: palette.accent,
      $pressed: { opacity: 0.8, duration: 120 },
    })
    .onClick(onTap);
}

/**
 * The point of the whole product: the same signs, read one by one and read
 * as a sentence. Showing both makes the difference obvious.
 */
export function comparison(naive: TextSource, assembled: TextSource): any {
  const asSource = (value: TextSource) => (typeof value === 'function' ? value : () => value);
  return UIColumn(
    UIRow(
      UIText('по словам').style({ ...smallText, width: 92, fontSize: 12 }),
      UIText(asSource(naive)).style({ fontSize: 14, color: palette.textMuted, flexGrow: 1 }),
    ).style({ alignItems: 'flex-start', gap: 8 }),
    UIRow(
      UIText('связно').style({ ...smallText, width: 92, fontSize: 12 }),
      UIText(asSource(assembled)).style({ fontSize: 14, fontWeight: 600, color: palette.text, flexGrow: 1 }),
    ).style({ alignItems: 'flex-start', gap: 8 }),
  ).style({ gap: 6 });
}
