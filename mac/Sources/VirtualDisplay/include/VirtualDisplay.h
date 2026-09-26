#import <CoreGraphics/CoreGraphics.h>
#import <Foundation/Foundation.h>

NS_ASSUME_NONNULL_BEGIN

/// An extra monitor that macOS treats like a plugged-in display: it shows up in System Settings → Displays,
/// windows can be dragged onto it and the cursor moves across to it. Nothing is attached; we capture its
/// pixels and stream them to the Quest.
///
/// Built on CoreGraphics' private CGVirtualDisplay (the API behind BetterDisplay and DeskPad). The classes are
/// looked up at runtime, so if a macOS update removes them, creation returns nil instead of crashing.
/// The display exists for as long as this object does.
@interface QDVirtualDisplay : NSObject

@property (nonatomic, readonly) CGDirectDisplayID displayID;

+ (BOOL)isSupported;

/// `width`×`height` are in points. With `hiDPI`, macOS renders at twice that in pixels (Retina).
/// `serial` should be stable per desktop so macOS remembers where you arranged it.
- (nullable instancetype)initWithName:(NSString *)name
                                width:(unsigned int)width
                               height:(unsigned int)height
                                hiDPI:(BOOL)hiDPI
                               serial:(unsigned int)serial;

@end

NS_ASSUME_NONNULL_END
