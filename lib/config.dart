/// 앱이 호출할 백엔드 주소.
///
/// 기본값은 지금 운영 중인 서버라서, 아무 옵션 없이 빌드하면 예전과 똑같이 동작한다.
/// 새 서버(기말 프로젝트용 Render 서비스)를 쓰려면 빌드할 때 주소를 넘긴다:
///
///   flutter build apk --release --dart-define=API_BASE_URL=https://새-서비스.onrender.com
///   flutter run --dart-define=API_BASE_URL=http://10.0.2.2:8000   (에뮬레이터 → 내 PC의 로컬 서버)
const String apiBaseUrl = String.fromEnvironment(
  'API_BASE_URL',
  defaultValue: 'https://academy-text-generator-api.onrender.com',
);
