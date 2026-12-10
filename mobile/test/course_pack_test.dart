import 'package:flutter_test/flutter_test.dart';
import 'package:pgc_app/models/course_pack.dart';

CoursePack pack(int credits, String expires) =>
    CoursePack.fromJson({'credits_remaining': credits, 'expires_at': expires});

void main() {
  test('lit la réponse du serveur, date en heure locale', () {
    final p = pack(7, '2027-09-12T10:00:00Z');
    expect(p.creditsRemaining, 7);
    expect(p.expiresAt.isUtc, isFalse);
    expect(p.expiresAt.toUtc(), DateTime.utc(2027, 9, 12, 10));
  });

  test('un seul carnet entamé : total et date de validité', () {
    final packs = [pack(7, '2027-09-12T10:00:00Z')];
    expect(packCreditsTotal(packs), 7);
    expect(packExpiryLines(packs), ['Expire le 12/09/2027']);
  });

  test('plusieurs carnets : une ligne par carnet entamé, épuisés ignorés', () {
    final packs = [
      pack(0, '2027-01-05T10:00:00Z'),
      pack(2, '2027-03-01T10:00:00Z'),
      pack(5, '2027-09-12T10:00:00Z'),
    ];
    expect(packCreditsTotal(packs), 7);
    expect(packExpiryLines(packs),
        ['2 cours expirent le 01/03/2027', '5 cours expirent le 12/09/2027']);
  });

  test('carnet épuisé : 0 et le dire', () {
    final packs = [pack(0, '2027-01-05T10:00:00Z')];
    expect(packCreditsTotal(packs), 0);
    expect(packExpiryLines(packs), ['Carnet épuisé']);
    expect(packExpiryLines([...packs, pack(0, '2027-02-05T10:00:00Z')]),
        ['Carnets épuisés']);
  });

  test('un seul cours restant sur un carnet parmi d’autres : singulier', () {
    expect(
        packExpiryLines(
            [pack(1, '2027-01-05T10:00:00Z'), pack(3, '2027-03-01T10:00:00Z')]),
        ['1 cours expire le 05/01/2027', '3 cours expirent le 01/03/2027']);
  });
}
