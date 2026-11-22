#import <Cocoa/Cocoa.h>
#import <WebKit/WebKit.h>
#import <UniformTypeIdentifiers/UniformTypeIdentifiers.h>

@interface FrameDelegate : NSObject <NSApplicationDelegate, NSWindowDelegate, WKScriptMessageHandler>
@property NSWindow *window;
@property WKWebView *web;
@property BOOL running;
@end

@implementation FrameDelegate
- (void)applicationDidFinishLaunching:(NSNotification *)notification {
    NSMenu *menu = [NSMenu new];
    NSMenuItem *item = [NSMenuItem new];
    [menu addItem:item];
    NSMenu *appMenu = [NSMenu new];
    [appMenu addItemWithTitle:@"Quit Frame" action:@selector(terminate:) keyEquivalent:@"q"];
    item.submenu = appMenu;
    NSMenuItem *editItem = [NSMenuItem new];
    [menu addItem:editItem];
    NSMenu *editMenu = [[NSMenu alloc] initWithTitle:@"Edit"];
    [editMenu addItemWithTitle:@"Cut" action:@selector(cut:) keyEquivalent:@"x"];
    [editMenu addItemWithTitle:@"Copy" action:@selector(copy:) keyEquivalent:@"c"];
    [editMenu addItemWithTitle:@"Paste" action:@selector(paste:) keyEquivalent:@"v"];
    [editMenu addItemWithTitle:@"Select All" action:@selector(selectAll:) keyEquivalent:@"a"];
    editItem.submenu = editMenu;
    NSApp.mainMenu = menu;
    WKWebViewConfiguration *config = [WKWebViewConfiguration new];
    [config.userContentController addScriptMessageHandler:self name:@"desktop"];
    self.web = [[WKWebView alloc] initWithFrame:NSZeroRect configuration:config];
    self.web.underPageBackgroundColor = [NSColor colorWithWhite:0.06 alpha:1];
    self.window = [[NSWindow alloc] initWithContentRect:NSMakeRect(0,0,1320,880)
        styleMask:NSWindowStyleMaskTitled | NSWindowStyleMaskClosable | NSWindowStyleMaskMiniaturizable | NSWindowStyleMaskResizable
        backing:NSBackingStoreBuffered defer:NO];
    self.window.title = @"Frame · Local Video Clipper";
    self.window.minSize = NSMakeSize(960,660);
    self.window.appearance = [NSAppearance appearanceNamed:NSAppearanceNameDarkAqua];
    self.window.backgroundColor = [NSColor colorWithWhite:0.06 alpha:1];
    self.window.contentView = self.web;
    self.window.delegate = self;
    [self.window center];
    [self.window makeKeyAndOrderFront:nil];
    NSURL *url = [NSURL URLWithString:NSProcessInfo.processInfo.arguments[1]];
    [self.web loadRequest:[NSURLRequest requestWithURL:url]];
    [NSApp activateIgnoringOtherApps:YES];
}
- (void)userContentController:(WKUserContentController *)controller didReceiveScriptMessage:(WKScriptMessage *)message {
    if (![message.body isKindOfClass:NSDictionary.class]) return;
    NSDictionary *data = message.body;
    if ([data[@"action"] isEqual:@"running"]) self.running = [data[@"value"] boolValue];
    if ([data[@"action"] isEqual:@"choose"]) {
        NSOpenPanel *panel = [NSOpenPanel openPanel];
        panel.canChooseDirectories = YES;
        panel.canChooseFiles = NO;
        panel.allowsMultipleSelection = NO;
        panel.prompt = @"Choose source folder";
        if ([data[@"root"] isKindOfClass:NSString.class]) panel.directoryURL = [NSURL fileURLWithPath:data[@"root"]];
        [panel beginSheetModalForWindow:self.window completionHandler:^(NSModalResponse response) {
            if (response == NSModalResponseOK && panel.URL.path) {
                NSData *encoded = [NSJSONSerialization dataWithJSONObject:@[panel.URL.path] options:0 error:nil];
                NSString *json = [[NSString alloc] initWithData:encoded encoding:NSUTF8StringEncoding];
                [self.web evaluateJavaScript:[NSString stringWithFormat:@"window.onFolderChosen(%@[0])",json] completionHandler:nil];
            }
        }];
    }
}
- (BOOL)canClose {
    if (!self.running) return YES;
    NSAlert *alert = [NSAlert new];
    alert.messageText = @"Clipping is still running";
    alert.informativeText = @"Use Stop queue in the app before closing. Finished clips and cached analysis stay saved.";
    [alert addButtonWithTitle:@"Keep open"];
    [alert runModal];
    return NO;
}
- (BOOL)windowShouldClose:(NSWindow *)sender { return [self canClose]; }
- (NSApplicationTerminateReply)applicationShouldTerminate:(NSApplication *)sender { return [self canClose] ? NSTerminateNow : NSTerminateCancel; }
- (BOOL)applicationShouldTerminateAfterLastWindowClosed:(NSApplication *)sender { return YES; }
@end

int main(int argc, const char *argv[]) {
    @autoreleasepool {
        if (argc == 3 && strcmp(argv[1], "--trash") == 0) {
            NSURL *url = [NSURL fileURLWithPath:@(argv[2])];
            NSError *error = nil;
            if ([NSFileManager.defaultManager trashItemAtURL:url resultingItemURL:NULL error:&error]) return 0;
            fprintf(stderr, "%s\n", error.localizedDescription.UTF8String);
            return 1;
        }
        NSApplication *app = NSApplication.sharedApplication;
        if (argc > 1 && strcmp(argv[1], "--choose-audio") == 0) {
            [app setActivationPolicy:NSApplicationActivationPolicyAccessory];
            NSOpenPanel *panel = [NSOpenPanel openPanel];
            panel.canChooseDirectories = NO;
            panel.canChooseFiles = YES;
            panel.allowsMultipleSelection = YES;
            NSMutableArray<UTType *> *types = [@[UTTypeMP3, UTTypeWAV, UTTypeMPEG4Audio, UTTypeAIFF] mutableCopy];
            for (NSString *extension in @[@"mp3", @"wav", @"m4a", @"aac", @"flac", @"aiff", @"aif", @"ogg", @"opus"]) {
                UTType *type = [UTType typeWithFilenameExtension:extension];
                if (type && ![types containsObject:type]) [types addObject:type];
            }
            panel.allowedContentTypes = types;
            panel.prompt = @"Add songs";
            panel.title = @"Frame · Add songs";
            [app activateIgnoringOtherApps:YES];
            NSMutableArray *paths = [NSMutableArray new];
            if ([panel runModal] == NSModalResponseOK) for (NSURL *url in panel.URLs) [paths addObject:url.path];
            NSData *encoded = [NSJSONSerialization dataWithJSONObject:paths options:0 error:nil];
            fwrite(encoded.bytes, 1, encoded.length, stdout);
            return 0;
        }
        if (argc > 1 && strcmp(argv[1], "--choose-images") == 0) {
            [app setActivationPolicy:NSApplicationActivationPolicyAccessory];
            NSOpenPanel *panel = [NSOpenPanel openPanel];
            panel.canChooseDirectories = YES;
            panel.canChooseFiles = YES;
            panel.allowsMultipleSelection = YES;
            NSMutableArray<UTType *> *types = [@[UTTypeFolder] mutableCopy];
            for (NSString *extension in @[@"jpg", @"jpeg", @"png", @"webp", @"heic", @"heif"]) {
                UTType *type = [UTType typeWithFilenameExtension:extension];
                if (type && ![types containsObject:type]) [types addObject:type];
            }
            panel.allowedContentTypes = types;
            panel.prompt = @"Add photos";
            panel.title = @"Frame · Add photos";
            [app activateIgnoringOtherApps:YES];
            NSMutableArray *paths = [NSMutableArray new];
            if ([panel runModal] == NSModalResponseOK) for (NSURL *url in panel.URLs) [paths addObject:url.path];
            NSData *encoded = [NSJSONSerialization dataWithJSONObject:paths options:0 error:nil];
            fwrite(encoded.bytes, 1, encoded.length, stdout);
            return 0;
        }
        if (argc > 1 && strcmp(argv[1], "--choose-folder") == 0) {
            [app setActivationPolicy:NSApplicationActivationPolicyAccessory];
            NSOpenPanel *panel = [NSOpenPanel openPanel];
            panel.canChooseDirectories = YES;
            panel.canChooseFiles = NO;
            panel.allowsMultipleSelection = NO;
            panel.prompt = @"Choose source folder";
            panel.title = @"Frame · Choose source folder";
            if (argc > 2) panel.directoryURL = [NSURL fileURLWithPath:@(argv[2])];
            [app activateIgnoringOtherApps:YES];
            id selection = [panel runModal] == NSModalResponseOK ? panel.URL.path : NSNull.null;
            NSData *encoded = [NSJSONSerialization dataWithJSONObject:selection options:NSJSONWritingFragmentsAllowed error:nil];
            fwrite(encoded.bytes, 1, encoded.length, stdout);
            return 0;
        }
        FrameDelegate *delegate = [FrameDelegate new];
        app.delegate = delegate;
        [app setActivationPolicy:NSApplicationActivationPolicyRegular];
        [app run];
    }
    return 0;
}
