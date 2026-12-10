// Scanner d'accès : un QR cadré dans le carré doré doit être lu.
//
// Rejoue le chemin du ReaderWidget (isolate, conversion, décodeur natif) sur
// des images caméra fabriquées, la caméra mise à part.
// Lancer sur un simulateur ou un téléphone :
//   flutter test integration_test/access_scan_window_test.dart -d <appareil>
import 'dart:io';
import 'dart:math';
import 'dart:typed_data';

import 'package:camera/camera.dart' hide ImageFormat;
import 'package:camera_platform_interface/camera_platform_interface.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:flutter_zxing/flutter_zxing.dart';
import 'package:integration_test/integration_test.dart';
import 'package:pgc_app/screens/access/access_scanner_screen.dart';
import 'package:qr/qr.dart';

// Même forme que le jeton de la carte membre (JWT, ~150 caractères).
const _token =
    'eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxMjMiLCJzY29wZSI6ImFjY2Vzc19jaGVjayIsImV4cCI6MTc2NTM3OTIwMH0.Qm9uam91ckxlc0FtaXNEdUdyYXBwbGluZzEyMzQ1Ng';

// Image caméra 720p (ResolutionPreset.high), en orientation capteur.
const _w = 1280, _h = 720;

/// Image en niveaux de gris : la carte (QR + marge blanche de 4 modules,
/// côté [size] px) au centre d'un fond sombre, floutée de [blur] px.
Uint8List _frameLuma(int size, int blur) {
  final qr = QrImage(
      QrCode.fromData(data: _token, errorCorrectLevel: QrErrorCorrectLevel.H));
  final n = qr.moduleCount + 8;
  final luma = Uint8List(_w * _h)..fillRange(0, _w * _h, 90);
  final ox = (_w - size) ~/ 2, oy = (_h - size) ~/ 2;
  for (var y = 0; y < size; y++) {
    for (var x = 0; x < size; x++) {
      final my = y * n ~/ size - 4, mx = x * n ~/ size - 4;
      final dark = my >= 0 &&
          mx >= 0 &&
          my < qr.moduleCount &&
          mx < qr.moduleCount &&
          qr.isDark(my, mx);
      luma[(oy + y) * _w + ox + x] = dark ? 20 : 235;
    }
  }
  return blur == 0 ? luma : _boxBlur(luma, blur);
}

Uint8List _boxBlur(Uint8List src, int r) {
  final tmp = Uint8List(_w * _h), out = Uint8List(_w * _h);
  for (var pass = 0; pass < 2; pass++) {
    final from = pass == 0 ? src : tmp, to = pass == 0 ? tmp : out;
    for (var y = 0; y < _h; y++) {
      for (var x = 0; x < _w; x++) {
        var s = 0, n = 0;
        for (var k = -r; k <= r; k++) {
          final xx = pass == 0 ? x + k : x, yy = pass == 0 ? y : y + k;
          if (xx >= 0 && xx < _w && yy >= 0 && yy < _h) {
            s += from[yy * _w + xx];
            n++;
          }
        }
        to[y * _w + x] = s ~/ n;
      }
    }
  }
  return out;
}

/// Ce que livre le plugin camera : BGRA à lignes rembourrées sur iOS,
/// YUV420 sur Android.
CameraImage _cameraImage(Uint8List luma) {
  if (Platform.isIOS) {
    const stride = _w * 4 + 64;
    final bgra = Uint8List(stride * _h);
    for (var y = 0; y < _h; y++) {
      for (var x = 0; x < _w; x++) {
        final v = luma[y * _w + x], o = y * stride + 4 * x;
        bgra[o] = v;
        bgra[o + 1] = v;
        bgra[o + 2] = v;
        bgra[o + 3] = 255;
      }
    }
    return CameraImage.fromPlatformInterface(CameraImageData(
      format:
          const CameraImageFormat(ImageFormatGroup.bgra8888, raw: 1111970369),
      planes: [
        CameraImagePlane(
            bytes: bgra,
            bytesPerRow: stride,
            bytesPerPixel: 4,
            width: _w,
            height: _h),
      ],
      width: _w,
      height: _h,
    ));
  }
  final chroma = Uint8List(_w * _h ~/ 4)..fillRange(0, _w * _h ~/ 4, 128);
  CameraImagePlane half() => CameraImagePlane(
      bytes: chroma,
      bytesPerRow: _w ~/ 2,
      bytesPerPixel: 1,
      width: _w ~/ 2,
      height: _h ~/ 2);
  return CameraImage.fromPlatformInterface(CameraImageData(
    format: const CameraImageFormat(ImageFormatGroup.yuv420, raw: 35),
    planes: [
      CameraImagePlane(
          bytes: luma,
          bytesPerRow: _w,
          bytesPerPixel: 1,
          width: _w,
          height: _h),
      half(),
      half(),
    ],
    width: _w,
    height: _h,
  ));
}

void main() {
  IntegrationTestWidgetsFlutterBinding.ensureInitialized();

  testWidgets('un QR cadré dans le carré doré est lu', (tester) async {
    await tester.runAsync(() async {
      // Le carré doré fait kScanBoxFraction du petit côté de l'écran, que le
      // petit côté de l'image couvre au moins : dans l'image, il mesure donc
      // au plus kScanBoxFraction × 720 px. Une carte qui le remplit doit passer.
      final boxMax = (kScanBoxFraction * _h).round();
      // Même découpe que ReaderWidget.processImageStream.
      final crop = (min(_w, _h) * kScanCropPercent).round();
      final failures = <String>[];

      await zx.startCameraProcessing();
      try {
        for (final size in [280, 400, boxMax]) {
          for (final blur in [0, 2]) {
            final code = await zx.processCameraImage(
              _cameraImage(_frameLuma(size, blur)),
              DecodeParams(
                imageFormat:
                    Platform.isIOS ? ImageFormat.bgra : ImageFormat.lum,
                format: Format.qrCode,
                width: _w,
                height: _h,
                cropLeft: (_w - crop) ~/ 2,
                cropTop: (_h - crop) ~/ 2,
                cropWidth: crop,
                cropHeight: crop,
              ),
            );
            if (!code.isValid || code.text != _token) {
              failures.add('carte de $size px, flou $blur px');
            }
          }
        }
      } finally {
        zx.stopCameraProcessing();
      }
      expect(failures, isEmpty, reason: 'QR non lus : $failures');
    });
  });
}
