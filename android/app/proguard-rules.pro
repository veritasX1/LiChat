# uniffi + JNA: the generated bindings and JNA itself are found by reflection.
-keep class com.sun.jna.** { *; }
-keep class * implements com.sun.jna.** { *; }
-keep class uniffi.lichat_core.** { *; }
-dontwarn java.awt.**
# Voice calls (1ce3a760): libwebrtc's native side looks up its Java classes by name.
-keep class org.webrtc.** { *; }
-dontwarn org.webrtc.**
