/**
 * О проекте: что делает приложение, как устроен алгоритм и где его границы.
 */
import { corpusStats } from '../app/stats';
import { palette, smallText } from '../theme';
import { cardBox, heading, sectionTitle } from '../ui/widgets';
import { tabBar } from '../ui/nav';

function paragraph(text: string): any {
  return UIText(text).style({
    fontSize: 14,
    color: palette.text,
    lineHeight: '1.5em',
  });
}

function step(number: string, title: string, text: string): any {
  return UIRow(
    UIText(number).style({
      width: 26,
      height: 26,
      borderRadius: 13,
      bgColor: palette.accentSoft,
      color: palette.accent,
      fontSize: 13,
      fontWeight: 700,
      textAlign: 'center',
      lineHeight: '26px',
    }),
    UIColumn(
      UIText(title).style({ fontSize: 14, fontWeight: 600, color: palette.text }),
      UIText(text).style({ ...smallText, fontSize: 13, lineHeight: '1.45em' }),
    ).style({ flexGrow: 1, gap: 2, alignItems: 'flex-start' }),
  ).style({ gap: 10, alignItems: 'flex-start' });
}

export function aboutScreen(screens: Record<string, any>): any {
  const stats = corpusStats();

  const body = UIScrollable(
    heading('О проекте', 'Глосса 0.3.0 · le.codes 48'),
    cardBox(
      sectionTitle('ЧТО ЭТО'),
      paragraph(
        'Глосса собирает связную русскую фразу из последовательности жестов русского жестового языка. ' +
          'Распознаватель (или переводчик) даёт отдельные слова — «мама», «мыть», «чашка», — а приложение ' +
          'восстанавливает то, чего в жестовой записи нет: падежи, предлоги, лицо и время глагола, союзы, порядок слов и знаки препинания.',
      ),
      paragraph('На выходе — «Мама моет чашку», а не «мама мыть чашка».'),
    ),
    cardBox(
      sectionTitle('КАК УСТРОЕН АЛГОРИТМ'),
      step('1', 'Разбор', 'Каждый жест получает часть речи и роль: подлежащее, дополнение, направление, место, время, отрицание, вопрос.'),
      step('2', 'Грамматика', 'Падеж и число существительных, род и согласование прилагательных, лицо и время глагола, вид. Предлоги выбираются по модели управления глагола.'),
      step('3', 'Сборка', 'Порядок слов, союзы «и» и «а», обращения, двоеточие после глаголов речи, запятые и вопросительный знак.'),
      step('4', 'Проверка', 'Каждое правило проверяется на корпусе из 160 уроков приложения и на 176 эталонных парах «жесты → фраза».'),
    ),
    cardBox(
      sectionTitle('ЦИФРЫ'),
      paragraph(`Дословно совпадает с эталоном: ${stats.exact} из ${stats.total} фраз (${stats.percent} %).`),
      paragraph('Остальные фразы собираются в грамматически верный, но иной по формулировке вариант — например, «Сейчас хорошая погода» вместо «Сегодня хорошая погода».'),
      paragraph('Словарь: около 180 словарных статей с готовыми парадигмами; неизвестные жесты разбираются по окончаниям и не ломают предложение.'),
    ),
    cardBox(
      sectionTitle('ГРАНИЦЫ'),
      paragraph('Алгоритм правиловой и работает офлайн: без интернета, без отправки жестов на сервер. Он не заменяет переводчика РЖЯ и не учитывает немануальные компоненты жеста (мимику, направление взгляда, положение корпуса).'),
      paragraph('В Android распознавание выполняют Easy_sign / Slovo. Здесь — ручной ввод, внешние гипотезы и экспериментальные подсказки облачного ИИ по отдельному фото. Это не полноценное распознавание РЖЯ.'),
    ),
    cardBox(
      sectionTitle('ОТКУДА ВЗЯЛОСЬ'),
      paragraph('Проект вырос из Android-приложения «РЖЯ AI Studio» (автор — Каторгин Алексей Александрович): оттуда взяты уроки, словарь жестов и модель распознавания.'),
      paragraph('Для хакатона le.codes 48 приложение переименовано в «Глоссу», а сборка предложений переписана как переносимый движок на TypeScript — тот же алгоритм работает и в Android-версии.'),
    ),
  ).style({ flexGrow: 1, px: 'comfort-x', pt: 8, pb: 24, gap: 12 });

  return UIScreen(body, tabBar('about', screens)).style({ bgColor: palette.bg, pt: 'comfort-top' });
}
