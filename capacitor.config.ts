import type { CapacitorConfig } from '@capacitor/cli';

const config: CapacitorConfig = {
  appId: 'com.ownwords.youci',
  appName: '有词',
  webDir: '.cache/ios-web',
  server: {
    hostname: 'localhost',
    iosScheme: 'capacitor',
  },
  ios: {
    scheme: 'App',
  },
};

export default config;
