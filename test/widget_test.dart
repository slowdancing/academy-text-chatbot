import 'package:flutter_test/flutter_test.dart';

import 'package:academy_text_generator/main.dart';

void main() {
  testWidgets('앱이 뜨고 주요 화면 요소가 보인다', (WidgetTester tester) async {
    await tester.pumpWidget(const AcademyTextGeneratorApp());
    await tester.pumpAndSettle();

    expect(find.text('학습 안내문 생성기'), findsOneWidget);
    // 기본값으로 채워진 학생 이름
    expect(find.text('강다영'), findsWidgets);
  });
}
