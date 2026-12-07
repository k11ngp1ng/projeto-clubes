namespace Clubes.App;

public class App : Application
{
    public App() => AppColors.Initialize(this);

    internal static NavigationPage Login() => new(new LoginPage())
    {
        BarBackgroundColor = FormPage.Green,
        BarTextColor = Colors.White
    };

    protected override Window CreateWindow(IActivationState? activationState)
    {
        var window = new Window(Login()) { Title = "Projeto Clubes" };
        window.Created += (_, _) => AppColors.SyncNativeTheme();
        window.Activated += (_, _) => AppColors.SyncNativeTheme();
        return window;
    }
}
