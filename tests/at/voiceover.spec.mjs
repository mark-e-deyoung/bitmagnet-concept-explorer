import {voiceOverTest as test} from '@guidepup/playwright';
import {nativeJourney} from './native-journey.mjs';
test('Native VoiceOver / WebKit speech and search/concept actions',async({page,voiceOver},info)=>nativeJourney(page,voiceOver,info));
