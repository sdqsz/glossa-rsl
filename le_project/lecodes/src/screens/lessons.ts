/**
 * Lessons: the 160 exercises of the Glossa Android app, assembled on the fly.
 * The reference sentence of each lesson is the title; the assembler output is
 * compared with it, so the demo doubles as a self-test.
 */
import { LESSONS } from '../data/lessons';
import type { Lesson, LessonLevel } from '../data/lessons';
import { assemble } from '../core/glossa-core';
import type { Assembly } from '../core/glossa-core';
import { matchesReference, naiveText } from '../app/glosses';
import { corpusStats } from '../app/stats';
import { palette, smallText } from '../theme';
import { cardBox, chip, comparison, heading, primaryButton, sectionTitle } from '../ui/widgets';
import { tabBar } from '../ui/nav';

import { LESSONS as ANDROID_LESSONS } from '../data/lessons-android';
import { progress,completeLesson } from '../app/store';
import { gestureCard } from './extras';
import { parseGlossLine } from '../app/glosses';

const LEVELS: Array<{ id: 'all' | LessonLevel; label: string }> = [
  { id: 'all', label: 'Все' },
  { id: 'А', label: 'А · слова' },
  { id: 'Б', label: 'Б · фразы' },
  { id: 'В', label: 'В · предложения' },
];

function levelBadge(level: LessonLevel): any {
  return UIText(level).style({
    width: 26,
    fontSize: 13,
    fontWeight: 700,
    color: palette.accent,
    textAlign: 'center',
  });
}

function lessonRow(lesson: Lesson): any {
  const glosses = lesson.tokens.map((alts) => alts[0]).join(' · ');
  return UIButton(
    UIRow(
      levelBadge(lesson.level),
      UIColumn(
        UIText(lesson.title).style({ fontSize: 15, fontWeight: 600, color: palette.text }),
        UIText(glosses).style({ fontSize: 12, color: palette.textMuted }),
      ).style({ flexGrow: 1, gap: 2, alignItems: 'flex-start' }),
      UIText('›').style({ fontSize: 20, color: palette.textMuted }),
    ).style({ gap: 10, alignItems: 'center' }),
  )
    .style({
      height: 60,
      px: 12,
      borderRadius: 12,
      bgColor: palette.surface,
      border: `1px solid ${palette.border}`,
      alignItems: 'stretch',
      justifyContent: 'center',
    })
    .named(`lesson-${lesson.id}`)
    .onClick(() => Router.push(lessonScreen(lesson)));
}

function backBar(): any {
  return UIButton(UIText('← Назад').style({ fontSize: 14, color: palette.text }))
    .style({ height: 40, px: 14, alignSelf: 'flex-start', borderRadius: 10, bgColor: palette.surfaceAlt })
    .named('back')
    .onClick(() => Router.pop());
}

function traceList(result: () => Assembly | null): any {
  return UIColumn(() => {
    const current = result();
    if (!current) return [];
    return current.tokens.map((token) =>
      UIRow(
        UIText(token.gloss).style({ width: 104, fontSize: 13, color: palette.textMuted }),
        UIText('→').style({ width: 16, fontSize: 13, color: palette.textMuted }),
        UIText(token.form).style({ flexGrow: 1, fontSize: 14, color: palette.text }),
      ).style({ gap: 6, alignItems: 'center' }),
    );
  }).style({ gap: 8 });
}

export function lessonScreen(lesson: Lesson): any {
  const result = signal<Assembly | null>(assemble(lesson.tokens));
  const exercise = UITextArea({placeholder:'Введите жесты по порядку'}).style({minHeight:70,color:palette.text,bgColor:palette.surfaceAlt,p:10});
  const feedback=signal('');
  const original=ANDROID_LESSONS.find(x=>x.title===lesson.title&&x.level===lesson.level);
  const checkExercise=()=>{const got=parseGlossLine(exercise.value);const ok=got.length===lesson.tokens.length&&got.every((g,i)=>g.some(w=>lesson.tokens[i].some(expected=>matchesReference(w,expected))));if(ok){completeLesson(String(lesson.id));feedback.value='Задание выполнено!';}else feedback.value='Последовательность не совпала. Попробуйте ещё раз.';};
  const check = () => {
    result.value = assemble(lesson.tokens);
  };
  const matches = () => matchesReference(result.value?.text ?? '', lesson.title);

  const body = UIScrollable(
    heading(lesson.title, `Уровень ${lesson.level} · ${lesson.topic}`),
    cardBox(
      sectionTitle('ЖЕСТЫ ЗАДАНИЯ'),
      UIText(lesson.tokens.map((alts) => alts[0]).join('   →   ')).style({
        fontSize: 16,
        color: palette.text,
        lineHeight: '1.5em',
      }),
      primaryButton('Собрать заново', check).named('lesson-run').style({ width: '100%' }),
    ),
    cardBox(
      sectionTitle('ЧТО СОБРАЛОСЬ'),
      UIText(() => result.value?.text ?? '—').style({
        fontSize: 22,
        fontWeight: 700,
        color: palette.text,
        lineHeight: '1.35em',
      }),
      UIText(() => (matches() ? 'совпало с эталоном урока' : 'эталон урока: ' + lesson.title)).style({
        fontSize: 12,
        color: () => (matches() ? palette.good : palette.bad),
      }),
      comparison(
        () => naiveText(lesson.tokens),
        () => result.value?.text ?? '—',
      ),
    ),
    cardBox(sectionTitle('РАЗБОР'), traceList(() => result.value)),
    cardBox(sectionTitle('ПРАКТИКА'),UIText(original?.explanation??'').style(smallText),exercise,primaryButton('Проверить последовательность',checkExercise),UIText(()=>feedback.value).style({color:palette.text}),UIText(()=>progress.value.includes(String(lesson.id))?'Пройдено':'Не пройдено').style(smallText)),
    ...lesson.tokens.map(g=>gestureCard(g[0])),
  ).style({ flexGrow: 1, px: 'comfort-x', pt: 8, pb: 24, gap: 12 });

  return UIScreen(UIRow(backBar()).style({ px: 'comfort-x', pt: 6, pb: 6 }), body).style({
    bgColor: palette.bg,
    pt: 'comfort-top',
  });
}

export function lessonsScreen(screens: Record<string, any>): any {
  const level = signal<'all' | LessonLevel>('all');
  const query=signal('');
  const filtered = computed(() =>
    LESSONS.filter((lesson) => (level.value === 'all' || lesson.level === level.value) && (lesson.title+' '+lesson.topic).toLowerCase().includes(query.value.toLowerCase())),
  );
  const stats = corpusStats();

  const list = UIVirtualizedList<Lesson>({
    data: () => filtered.value,
    keyOf: (lesson: Lesson) => String(lesson.id),
    estimatedHeight: 72,
    render: (lesson: Lesson) => lessonRow(lesson),
    overscan: 240,
  }).style({ flexGrow: 1, width: '100%' });

  return UIScreen(
    UIColumn(
      heading('Уроки', `${stats.exact} из ${stats.total} эталонных фраз собираются дословно`),
      UIRow(
        ...LEVELS.map((item) =>
          chip(item.label, () => {
            level.value = item.id;
          }, () => level.value === item.id),
        ),
      ).style({ flexWrap: 'wrap', gap: 8 }),
      UIInput().style({height:44,placeholder:'Поиск слов, фраз и тем',color:palette.text,bgColor:palette.surfaceAlt,p:10}).onChange(v=>{query.value=v;}),
      UIText(()=>`Пройдено: ${progress.value.length} / ${LESSONS.length}`).style(smallText),
      list,
    ).style({ flexGrow: 1, px: 'comfort-x', pt: 8, gap: 12 }),
    tabBar('lessons', screens),
  ).style({ bgColor: palette.bg, pt: 'comfort-top' });
}
