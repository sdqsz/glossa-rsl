/**
 * Глосса — приложение для le.codes.
 *
 * Точка входа: собирает три экрана и открывает первый из них.
 * SDK подключён глобально (UIScreen, UIText, signal, Router…), импортов SDK нет.
 */
import { palette } from './src/theme';
import { lessonsScreen } from './src/screens/lessons';
import { aboutScreen } from './src/screens/about';

import { translatorScreen } from './src/screens/translator';
import { dictionaryScreen, moreScreen } from './src/screens/extras';

const screens: Record<string, any> = {};

screens.lessons = lessonsScreen(screens);
screens.about = aboutScreen(screens);

screens.translator = translatorScreen(screens);
screens.dictionary = dictionaryScreen(screens);
screens.more = moreScreen(screens);
Router.init(screens.translator);

console.log('Глосса 0.3.0 запущена', palette.accent);
