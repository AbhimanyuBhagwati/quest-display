#import "VirtualDisplay.h"

// Private CoreGraphics classes, declared from their public runtime interface (as DeskPad does). They are only
// ever reached through NSClassFromString, so nothing here links against a private symbol.

@interface CGVirtualDisplayDescriptor : NSObject
@property (retain, nonatomic) dispatch_queue_t queue;
@property (retain, nonatomic) NSString *name;
@property (nonatomic) unsigned int maxPixelsWide;
@property (nonatomic) unsigned int maxPixelsHigh;
@property (nonatomic) CGSize sizeInMillimeters;
@property (nonatomic) unsigned int productID;
@property (nonatomic) unsigned int vendorID;
@property (nonatomic) unsigned int serialNum;
@property (copy, nonatomic) void (^terminationHandler)(id, id);
@end

@interface CGVirtualDisplayMode : NSObject
- (instancetype)initWithWidth:(unsigned int)width height:(unsigned int)height refreshRate:(double)refreshRate;
@end

@interface CGVirtualDisplaySettings : NSObject
@property (retain, nonatomic) NSArray *modes;
@property (nonatomic) unsigned int hiDPI;
@end

@interface CGVirtualDisplay : NSObject
@property (readonly, nonatomic) unsigned int displayID;
- (instancetype)initWithDescriptor:(CGVirtualDisplayDescriptor *)descriptor;
- (BOOL)applySettings:(CGVirtualDisplaySettings *)settings;
@end

@implementation QDVirtualDisplay {
    CGVirtualDisplay *_display;
    // macOS applies the settings asynchronously; keep them (and the descriptor) alive as long as the display.
    // Created off the main run loop's own autorelease pool, they would otherwise be freed before the display
    // gets its mode, and it would stay mode-less (listed as online but unusable).
    CGVirtualDisplayDescriptor *_descriptor;
    CGVirtualDisplaySettings *_settings;
}

+ (BOOL)isSupported {
    return NSClassFromString(@"CGVirtualDisplay") && NSClassFromString(@"CGVirtualDisplayDescriptor") &&
           NSClassFromString(@"CGVirtualDisplaySettings") && NSClassFromString(@"CGVirtualDisplayMode");
}

- (nullable instancetype)initWithName:(NSString *)name
                                width:(unsigned int)width
                               height:(unsigned int)height
                                hiDPI:(BOOL)hiDPI
                               serial:(unsigned int)serial {
    if (!(self = [super init]) || ![QDVirtualDisplay isSupported]) return nil;
    unsigned int scale = hiDPI ? 2 : 1;

    CGVirtualDisplayDescriptor *descriptor = [[NSClassFromString(@"CGVirtualDisplayDescriptor") alloc] init];
    descriptor.queue = dispatch_get_main_queue();
    descriptor.name = name;
    descriptor.maxPixelsWide = width * scale;
    descriptor.maxPixelsHigh = height * scale;
    // About 110 points per inch, like a MacBook screen, so macOS picks sensible defaults.
    descriptor.sizeInMillimeters = CGSizeMake(width * 25.4 / 110.0, height * 25.4 / 110.0);
    descriptor.vendorID = 0x5144;  // "QD"
    descriptor.productID = 0x0001;
    descriptor.serialNum = serial;
    descriptor.terminationHandler = ^(id display, id reason) {
        NSLog(@"Virtual display %@ was terminated: %@", name, reason);
    };

    _descriptor = descriptor;
    _display = [[NSClassFromString(@"CGVirtualDisplay") alloc] initWithDescriptor:descriptor];
    if (!_display || _display.displayID == 0) return nil;

    // The mode is given in points. With hiDPI, macOS offers it as a Retina mode at twice the pixels (as long as
    // maxPixels allows) and picks that by default. A mode given in pixels only gets a 1x variant at that size.
    // 120 Hz, so a desktop can be captured at up to 120 fps like a ProMotion screen; 60 if macOS won't take it.
    CGVirtualDisplaySettings *settings = [[NSClassFromString(@"CGVirtualDisplaySettings") alloc] init];
    settings.hiDPI = hiDPI ? 1 : 0;
    for (NSNumber *rate in @[@120, @60]) {
        settings.modes = @[[[NSClassFromString(@"CGVirtualDisplayMode") alloc] initWithWidth:width
                                                                                      height:height
                                                                                 refreshRate:rate.doubleValue]];
        if ([_display applySettings:settings]) {
            _settings = settings;
            return self;
        }
    }
    return nil;
}

- (CGDirectDisplayID)displayID {
    return _display.displayID;
}

@end
