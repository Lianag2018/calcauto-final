import React, { useEffect, useRef, useState } from 'react';
import { View, Text, StyleSheet, Animated, useWindowDimensions } from 'react-native';
import { LogoOpening } from './LogoOpening';

// Un seul écran d'ouverture, du premier instant jusqu'au calculateur prêt : le logo
// eTradeValue, dont l'auto entre par la droite et allume ses phares. Plus de compte-tours.
export const OpeningMark: React.FC<{ motion?: 'once' | 'loop'; note?: string }> = ({ motion = 'loop', note }) => {
  const { width } = useWindowDimensions();
  // Le logo remplit presque la largeur du téléphone, sans devenir géant sur un grand écran.
  const logoWidth = Math.round(Math.max(280, Math.min(width * 0.92, 620)));
  return (
    <View style={styles.mark}>
      <LogoOpening width={logoWidth} motion={motion} />
      {/* La place de la note est toujours réservée : le logo ne bouge pas quand elle apparaît. */}
      <Text style={styles.note}>{note || ' '}</Text>
    </View>
  );
};

interface AnimatedSplashScreenProps {
  visible: boolean;
  onFinish: () => void;
  // Tant que « hold » est vrai (programmes en chargement), l'écran reste affiché.
  hold?: boolean;
}

export const AnimatedSplashScreen: React.FC<AnimatedSplashScreenProps> = ({ visible, onFinish, hold = false }) => {
  const fadeAnim = useRef(new Animated.Value(1)).current;
  const [minimumShown, setMinimumShown] = useState(false);

  useEffect(() => {
    if (!visible) return;
    const timer = setTimeout(() => setMinimumShown(true), 1200);
    return () => clearTimeout(timer);
  }, [visible]);

  useEffect(() => {
    if (!visible || !minimumShown || hold) return;
    Animated.timing(fadeAnim, { toValue: 0, duration: 350, useNativeDriver: true }).start(() => onFinish());
  }, [visible, minimumShown, hold]);

  if (!visible) return null;

  return (
    <Animated.View style={[styles.container, { opacity: fadeAnim }]}>
      <OpeningMark motion="loop" />
    </Animated.View>
  );
};

const styles = StyleSheet.create({
  container: {
    ...StyleSheet.absoluteFillObject,
    backgroundColor: '#07090e',
    justifyContent: 'center',
    alignItems: 'center',
    zIndex: 9999,
  },
  mark: {
    alignItems: 'center',
  },
  note: {
    color: '#b9c0cc',
    fontSize: 14,
    lineHeight: 20,
    minHeight: 40,
    textAlign: 'center',
    marginTop: 18,
    paddingHorizontal: 32,
  },
});
