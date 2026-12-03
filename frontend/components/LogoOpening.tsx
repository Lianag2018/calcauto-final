import React, { useEffect, useRef } from 'react';
import { View, Image, Animated, Easing, AccessibilityInfo } from 'react-native';

// L'ouverture de CalcAuto : le logo eTradeValue tel quel (rectangle, texte à gauche).
// Seule l'auto du logo bouge : elle arrive de la droite, se gare dans le cadran,
// puis allume ses phares avant et ses feux arrière.
//
// Trois images tirées du logo d'origine (1234 × 366) :
//  - etradevalue-fond.jpg : le logo sans l'auto ;
//  - etradevalue-auto.png : l'auto découpée (x 700, y 160, 460 × 180) ;
//  - etradevalue-phares.png : la lumière, sur une bande qui déborde de 280 à gauche
//    pour le faisceau.

const LOGO_W = 1234;
const LOGO_H = 366;
const CAR = { x: 700, y: 160, w: 460, h: 180 };
const BEAM = 280; // largeur du faisceau devant l'auto

const fond = require('../assets/images/etradevalue-fond.jpg');
const auto = require('../assets/images/etradevalue-auto.png');
const phares = require('../assets/images/etradevalue-phares.png');

// L'auto n'entre qu'une fois par chargement de la page : l'écran d'attente, puis
// l'écran du calculateur ou de connexion, reprennent l'auto déjà garée.
let alreadyArrived = false;

type Props = {
  width: number;
  /** 'once' : l'auto entre, phares allumés. 'loop' : idem, puis les phares respirent pendant l'attente. 'none' : image fixe. */
  motion?: 'once' | 'loop' | 'none';
};

export const LogoOpening: React.FC<Props> = ({ width, motion = 'once' }) => {
  const unit = width / LOGO_W;
  const parked = motion === 'none' || alreadyArrived;
  const drive = useRef(new Animated.Value(parked ? 1 : 0)).current;
  const lights = useRef(new Animated.Value(parked ? 1 : 0)).current;

  useEffect(() => {
    if (motion === 'none') return;
    let stopped = false;
    let running: Animated.CompositeAnimation | null = null;
    const to = (v: Animated.Value, value: number, duration: number, easing = Easing.linear) =>
      Animated.timing(v, { toValue: value, duration, easing, useNativeDriver: true });
    const breathe = () =>
      Animated.loop(Animated.sequence([to(lights, 0.55, 900, Easing.inOut(Easing.quad)), to(lights, 1, 900, Easing.inOut(Easing.quad))]));

    const start = (reduced: boolean) => {
      if (stopped) return;
      if (reduced || alreadyArrived) {
        alreadyArrived = true;
        drive.setValue(1);
        lights.setValue(1);
        if (!reduced && motion === 'loop') (running = breathe()).start();
        return;
      }
      const blink = Animated.sequence([
        to(lights, 1, 0), Animated.delay(100), to(lights, 0, 0), Animated.delay(100),
        to(lights, 1, 0), Animated.delay(100), to(lights, 0, 0), Animated.delay(100),
        to(lights, 1, 0),
      ]);
      running = Animated.sequence([
        Animated.delay(250),
        to(drive, 1, 1800, Easing.bezier(0.16, 0.84, 0.3, 1)),
        blink,
      ]);
      running.start(({ finished }) => {
        alreadyArrived = true;
        if (finished && !stopped && motion === 'loop') (running = breathe()).start();
      });
    };

    AccessibilityInfo.isReduceMotionEnabled()
      .then(start)
      .catch(() => start(false));
    return () => {
      stopped = true;
      running?.stop();
    };
  }, [motion, drive, lights]);

  // Départ : l'auto est entièrement hors du rectangle, à droite.
  const translateX = drive.interpolate({ inputRange: [0, 1], outputRange: [(LOGO_W - CAR.x + BEAM + 20) * unit, 0] });

  return (
    <View
      accessible
      accessibilityRole="image"
      accessibilityLabel="eTradeValue, évaluation automobile instantanée"
      style={{ width, height: LOGO_H * unit, overflow: 'hidden', borderRadius: 10 * unit, backgroundColor: '#07090e' }}
    >
      <Image source={fond} style={{ position: 'absolute', left: 0, top: 0, width, height: LOGO_H * unit }} resizeMode="stretch" />
      <Animated.View
        style={{
          position: 'absolute',
          left: (CAR.x - BEAM) * unit,
          top: CAR.y * unit,
          width: (CAR.w + BEAM) * unit,
          height: CAR.h * unit,
          transform: [{ translateX }],
        }}
      >
        <Image source={auto} style={{ position: 'absolute', left: BEAM * unit, top: 0, width: CAR.w * unit, height: CAR.h * unit }} resizeMode="stretch" />
        <Animated.Image
          source={phares}
          style={{ position: 'absolute', left: 0, top: 0, width: (CAR.w + BEAM) * unit, height: CAR.h * unit, opacity: lights }}
          resizeMode="stretch"
        />
      </Animated.View>
    </View>
  );
};

export default LogoOpening;
