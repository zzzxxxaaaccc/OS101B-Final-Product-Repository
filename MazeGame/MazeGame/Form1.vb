Imports System.Threading

Public Class Form1
    Public Shared IsRunning As Boolean = True

    Public Sub New()
        InitializeComponent()
        MoveToStart()
    End Sub

    Private Sub Finish_MouseEnter(sender As Object, e As EventArgs) Handles Finish.MouseEnter
        IsRunning = False
        MessageBox.Show("Well Done! You Completed the Maze!")
        Close()
    End Sub

    Private Sub MoveToStart()
        Dim StartingPoint As Point = Start.Location
        StartingPoint.Offset(Start.Size.Width \ 2, Start.Size.Height \ 2)
        Cursor.Position = PointToScreen(StartingPoint)
    End Sub

    Private Sub Wall_MouseEnter(sender As Object, e As EventArgs) Handles Label1.MouseEnter, Move12.MouseEnter, Move11.MouseEnter, Move7.MouseEnter, Move10.MouseEnter, Move6.MouseEnter, Move9.MouseEnter, Move5.MouseEnter, Move8.MouseEnter, Move4.MouseEnter, Move3.MouseEnter, Move1.MouseEnter, Move2.MouseEnter, Label38.MouseEnter, Label37.MouseEnter, Label36.MouseEnter, Label35.MouseEnter, Label34.MouseEnter, Label33.MouseEnter, Label32.MouseEnter, Label31.MouseEnter, Label30.MouseEnter, Label29.MouseEnter, Label28.MouseEnter, Label27.MouseEnter, Label26.MouseEnter, Label25.MouseEnter, Label24.MouseEnter, Label22.MouseEnter, Label21.MouseEnter, Label20.MouseEnter, Label19.MouseEnter, Label18.MouseEnter, Label17.MouseEnter, Label16.MouseEnter, Label14.MouseEnter, Label13.MouseEnter, Label12.MouseEnter, Label11.MouseEnter, Label10.MouseEnter, Label9.MouseEnter, Label7.MouseEnter, Label6.MouseEnter, Label5.MouseEnter, Label4.MouseEnter, Label2.MouseEnter
        MoveToStart()
    End Sub

    Public Class MovingBlock
        Private _XReturn As Boolean = False
        Private _YReturn As Boolean = False
        Private Block As Label
        Private Speed As Integer
        Private Startpoint As Point
        Private Endpoint As Point
        Private StepsPerCycle As Integer
        Private BlockThread As Thread

        Public Sub New()
        End Sub

        Public Sub Initialize(Block As Label, MoveEnd As Point, MoveSpeed As Integer, Optional StepsPerCycle As Integer = 1)
            Me.Block = Block
            Me.Startpoint = Block.Location
            Me.Endpoint = MoveEnd
            Me.Speed = MoveSpeed
            Me.StepsPerCycle = StepsPerCycle
        End Sub

        Public Sub StartThread()
            BlockThread = New Thread(AddressOf ThreadLoop)
            BlockThread.IsBackground = True
            BlockThread.Start()
        End Sub

        Private Sub ThreadLoop()
            Do While Form1.IsRunning
                Thread.Sleep(100)

                If Block.IsHandleCreated AndAlso Not Block.IsDisposed Then
                    Try
                        Block.Invoke(Sub()
                                         For i As Integer = 1 To StepsPerCycle
                                             MoveBlock()
                                         Next
                                     End Sub)
                    Catch ex As ObjectDisposedException
                        Exit Do
                    Catch ex As InvalidOperationException
                        Exit Do
                    End Try
                End If
            Loop
        End Sub

        Public Sub MoveBlock()
            Dim XStart As Integer = Startpoint.X
            Dim XEnd As Integer = Endpoint.X + XStart
            Dim YStart As Integer = Startpoint.Y
            Dim YEnd As Integer = Endpoint.Y + YStart

            Dim XMove As Integer = Speed * Math.Sign(XEnd - XStart)
            Dim YMove As Integer = Speed * Math.Sign(YEnd - YStart)

            Dim XPos As Integer = Block.Location.X
            Dim YPos As Integer = Block.Location.Y

            Dim XCheck As Integer = Math.Abs(XPos - XStart)
            Dim YCheck As Integer = Math.Abs(YPos - YStart)

            If Math.Abs(Endpoint.X) <= XCheck Then
                _XReturn = True
            ElseIf XCheck = 0 Then
                _XReturn = False
            End If

            If Math.Abs(Endpoint.Y) <= YCheck Then
                _YReturn = True
            ElseIf YCheck = 0 Then
                _YReturn = False
            End If

            If _XReturn Then
                Block.Location = New Point(XPos - XMove, YPos)
            Else
                Block.Location = New Point(XPos + XMove, YPos)
            End If

            XPos = Block.Location.X

            If _YReturn Then
                Block.Location = New Point(XPos, YPos - YMove)
            Else
                Block.Location = New Point(XPos, YPos + YMove)
            End If
        End Sub
    End Class

    Private Moving1 As New MovingBlock()
    Private Moving2 As New MovingBlock()
    Private Moving3 As New MovingBlock()
    Private Moving4 As New MovingBlock()
    Private Moving5 As New MovingBlock()
    Private Moving6 As New MovingBlock()
    Private Moving7 As New MovingBlock()
    Private Moving8 As New MovingBlock()
    Private Moving9 As New MovingBlock()
    Private Moving10 As New MovingBlock()
    Private Moving11 As New MovingBlock()
    Private Moving12 As New MovingBlock()

    Private Sub Form1_Load(sender As Object, e As EventArgs) Handles MyBase.Load
        IsRunning = True

        Moving1.Initialize(Move1, New Point(0, 500), 5)
        Moving2.Initialize(Move2, New Point(0, -200), 10)
        Moving3.Initialize(Move3, New Point(470, 0), 5)
        Moving4.Initialize(Move4, New Point(-550, -10), 5, 2)
        Moving5.Initialize(Move5, New Point(300, 250), 2)
        Moving6.Initialize(Move6, New Point(400, -150), 4, 3)
        Moving7.Initialize(Move7, New Point(300, 370), 20)
        Moving8.Initialize(Move8, New Point(100, 100), 1)
        Moving9.Initialize(Move9, New Point(-300, -340), 5, 2)
        Moving10.Initialize(Move10, New Point(-150, -140), 20, 2)
        Moving11.Initialize(Move11, New Point(-400, 300), 3)
        Moving12.Initialize(Move12, New Point(-500, -200), 5)

        Moving1.StartThread()
        Moving2.StartThread()
        Moving3.StartThread()
        Moving4.StartThread()
        Moving5.StartThread()
        Moving6.StartThread()
        Moving7.StartThread()
        Moving8.StartThread()
        Moving9.StartThread()
        Moving10.StartThread()
        Moving11.StartThread()
        Moving12.StartThread()
    End Sub

    Private Sub Form1_FormClosing(sender As Object, e As FormClosingEventArgs) Handles MyBase.FormClosing
        IsRunning = False
    End Sub
End Class