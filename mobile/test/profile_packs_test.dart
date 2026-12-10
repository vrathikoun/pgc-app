import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:provider/provider.dart';

import 'package:pgc_app/models/course_pack.dart';
import 'package:pgc_app/models/member.dart';
import 'package:pgc_app/providers/auth_provider.dart';
import 'package:pgc_app/screens/profile/profile_screen.dart';
import 'package:pgc_app/services/api_service.dart';

class _FakeApi extends ApiService {
  _FakeApi(this._packs);
  final Future<List<CoursePack>> Function() _packs;

  @override
  Future<List<CoursePack>> getMyPacks() => _packs();
}

class _FakeAuth extends AuthProvider {
  _FakeAuth(this._api);
  final ApiService _api;

  @override
  ApiService get api => _api;

  @override
  Member? get member => Member(
        id: 1,
        email: 'lea@example.com',
        firstName: 'Léa',
        lastName: 'Martin',
        role: 'member',
        isActive: true,
        subscriptionPlan: 'none',
      );
}

Future<void> _pumpProfile(
    WidgetTester tester, Future<List<CoursePack>> Function() packs) async {
  await tester.pumpWidget(ChangeNotifierProvider<AuthProvider>.value(
    value: _FakeAuth(_FakeApi(packs)),
    child: const MaterialApp(home: ProfileScreen()),
  ));
  await tester.pump(); // réponse de getMyPacks
}

void main() {
  testWidgets('un élève avec un carnet voit ses cours restants',
      (tester) async {
    await _pumpProfile(
        tester,
        () async => [
              CoursePack(creditsRemaining: 7, expiresAt: DateTime(2027, 9, 12)),
            ]);
    expect(find.text('Cours restants'), findsOneWidget);
    expect(find.text('7'), findsOneWidget);
    expect(find.text('Expire le 12/09/2027'), findsOneWidget);
  });

  testWidgets('plusieurs carnets : total et une ligne par carnet',
      (tester) async {
    await _pumpProfile(
        tester,
        () async => [
              CoursePack(creditsRemaining: 2, expiresAt: DateTime(2027, 3, 1)),
              CoursePack(
                  creditsRemaining: 20, expiresAt: DateTime(2027, 9, 12)),
            ]);
    expect(find.text('22'), findsOneWidget);
    expect(find.text('2 cours expirent le 01/03/2027'), findsOneWidget);
    expect(find.text('20 cours expirent le 12/09/2027'), findsOneWidget);
  });

  testWidgets('sans carnet, pas de ligne', (tester) async {
    await _pumpProfile(tester, () async => []);
    expect(find.text('Cours restants'), findsNothing);
  });

  testWidgets('serveur en erreur : le profil s’affiche sans la ligne',
      (tester) async {
    await _pumpProfile(tester, () async => throw ApiException('500'));
    expect(find.text('Cours restants'), findsNothing);
    expect(find.text('Mon profil'), findsOneWidget);
  });
}
