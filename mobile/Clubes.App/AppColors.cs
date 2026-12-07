namespace Clubes.App;

internal static class AppColors
{
    internal static readonly Color LightBackground = Color.FromArgb("#F6F8F6");
    internal static readonly Color DarkBackground = Color.FromArgb("#101B17");
    internal static readonly Color LightSurface = Colors.White;
    internal static readonly Color DarkSurface = Color.FromArgb("#20352B");
    internal static readonly Color LightText = Color.FromArgb("#172B25");
    internal static readonly Color DarkText = Color.FromArgb("#F1F6F3");
    internal static readonly Color LightMuted = Color.FromArgb("#445D52");
    internal static readonly Color DarkMuted = Color.FromArgb("#B7CCC0");
    internal static readonly Color LightHeading = Color.FromArgb("#155D49");
    internal static readonly Color DarkHeading = Color.FromArgb("#86D8B3");

    internal static int ThemeIndex => Preferences.Default.Get("appearance", "system") switch
    {
        "light" => 1,
        "dark" => 2,
        _ => 0
    };

    internal static void Initialize(Application app)
    {
        app.UserAppTheme = Theme(ThemeIndex);
        app.RequestedThemeChanged += (_, _) => app.Dispatcher.Dispatch(SyncNativeTheme);
    }

    internal static void SelectTheme(int index)
    {
        if (index is < 0 or > 2 || Application.Current is not { } app) return;
        Preferences.Default.Set("appearance", index == 1 ? "light" : index == 2 ? "dark" : "system");
        app.UserAppTheme = Theme(index);
        SyncNativeTheme();
    }

    private static AppTheme Theme(int index) => index switch
    {
        1 => AppTheme.Light,
        2 => AppTheme.Dark,
        _ => AppTheme.Unspecified
    };

    internal static void SyncNativeTheme()
    {
#if WINDOWS
        if (Application.Current is not { } app) return;
        var effective = app.UserAppTheme == AppTheme.Unspecified ? app.RequestedTheme : app.UserAppTheme;
        foreach (var window in app.Windows)
        {
            if (window.Handler?.PlatformView is Microsoft.UI.Xaml.Window native &&
                native.Content is Microsoft.UI.Xaml.FrameworkElement root)
                root.RequestedTheme = effective == AppTheme.Dark
                    ? Microsoft.UI.Xaml.ElementTheme.Dark : Microsoft.UI.Xaml.ElementTheme.Light;
        }
#endif
    }
}
